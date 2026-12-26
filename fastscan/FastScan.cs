// Disk View fast scan: the only part that runs with admin rights, and only for one scan.
//
// It opens ONE drive for reading, reads NTFS's own index of files (the MFT), and sends names, sizes and dates to the
// Disk View window that started it, through a pipe. Then it exits.
//   * The drive is opened with GENERIC_READ only. There is no code here that writes to a disk, a file or the registry.
//   * The pipe is opened for writing only: it takes no orders.
//   * Very small files keep their contents inside the index. Those bytes are skipped, never looked at or sent.
//   * No network code.
using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Pipes;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Win32.SafeHandles;

[assembly: AssemblyTitle("Disk View fast scan (reads only)")]
[assembly: AssemblyProduct("Disk View")]
[assembly: AssemblyVersion("1.1.0.0")]

static class Native
{
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    static extern SafeFileHandle CreateFileW(string name, uint access, uint share, IntPtr sec, uint how, uint flags, IntPtr template);

    const uint GENERIC_READ = 0x80000000, SHARE_ALL = 7, OPEN_EXISTING = 3, SEQUENTIAL = 0x08000000;

    public static Stream OpenForReading(string path)
    {
        SafeFileHandle h = CreateFileW(path, GENERIC_READ, SHARE_ALL, IntPtr.Zero, OPEN_EXISTING, SEQUENTIAL, IntPtr.Zero);
        if (h.IsInvalid) throw new IOException(new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error()).Message);
        return new FileStream(h, FileAccess.Read, 1);
    }
}

sealed class Name { public int Record, Parent, At; public byte Length; }

// What one block of the index says. Facts found in extension records are kept apart: they belong to another record.
sealed class Block
{
    public readonly List<Name> Names = new List<Name>();
    public char[] Chars = new char[1 << 16];
    public int Used;
    public readonly List<long[]> Extra = new List<long[]>();  // {base record, what, value}
    public readonly List<int> Torn = new List<int>();  // records Windows was updating while we read them
}

sealed class Index
{
    const int DIR = 1, LINK = 16, CLOUD = 8;
    const uint WOF = 0x80000017;

    readonly Stream disk;
    readonly Func<bool> stop;
    readonly Action<long, long> progress;
    int sector, cluster, recordSize, records;
    readonly List<long[]> runs = new List<long[]>();  // {first cluster in the index, count, place on disk}
    long[] size, packed, stamp;
    byte[] live, flags, wof, links;
    public int Bad, Orphans;

    public Index(Stream disk, Func<bool> stop, Action<long, long> progress) { this.disk = disk; this.stop = stop; this.progress = progress; }

    // -- reading --------------------------------------------------------------------------------------------------------
    void ReadDisk(long at, byte[] buf, int off, int n)
    {
        disk.Position = at;
        while (n > 0)
        {
            int got = disk.Read(buf, off, n);
            if (got <= 0) throw new IOException("The drive ended too early.");
            off += got; n -= got;
        }
    }

    void ReadIndex(long at, byte[] buf, int n)
    {
        int off = 0;
        while (n > 0)
        {
            long vcn = at / cluster; long[] run = null;
            foreach (long[] r in runs) if (vcn >= r[0] && vcn < r[0] + r[1]) { run = r; break; }
            if (run == null) throw new IOException("Part of the file index couldn't be located.");
            long into = at - run[0] * cluster;
            int take = (int)Math.Min(n, run[1] * cluster - into);
            ReadDisk(run[2] * cluster + into, buf, off, take);
            at += take; off += take; n -= take;
        }
    }

    static ushort U16(byte[] b, int i) { return BitConverter.ToUInt16(b, i); }
    static uint U32(byte[] b, int i) { return BitConverter.ToUInt32(b, i); }
    static long I64(byte[] b, int i) { return BitConverter.ToInt64(b, i); }

    // NTFS marks the end of every 512 bytes, so a half-written record can be recognised. Put the real bytes back.
    bool Mend(byte[] b, int at)
    {
        int us = U16(b, at + 4), n = U16(b, at + 6);
        if (n != recordSize / 512 + 1 || us + n * 2 > recordSize) return false;
        ushort mark = U16(b, at + us);
        for (int i = 1; i < n; i++)
        {
            int end = at + i * 512 - 2;
            if (U16(b, end) != mark) return false;
            b[end] = b[at + us + i * 2]; b[end + 1] = b[at + us + i * 2 + 1];
        }
        return true;
    }

    static List<long[]> Runs(byte[] b, int p, int end, long vcn)
    {
        List<long[]> o = new List<long[]>(); long lcn = 0;
        while (p < end && b[p] != 0)
        {
            int nl = b[p] & 15, ol = b[p] >> 4; p++;
            if (nl == 0 || nl > 8 || ol > 8 || p + nl + ol > end) throw new IOException("The file index is damaged.");
            long n = 0, d = 0;
            for (int i = 0; i < nl; i++) n |= (long)b[p + i] << (8 * i);
            p += nl;
            for (int i = 0; i < ol; i++) d |= (long)b[p + i] << (8 * i);
            if (ol > 0 && ol < 8 && (b[p + ol - 1] & 0x80) != 0) d |= -1L << (8 * ol);
            p += ol; lcn += d;
            o.Add(new long[] { vcn, n, ol == 0 ? -1 : lcn });
            vcn += n;
        }
        return o;
    }

    static bool Is(byte[] b, int at) { return b[at] == 'F' && b[at + 1] == 'I' && b[at + 2] == 'L' && b[at + 3] == 'E'; }

    IEnumerable<int> Attributes(byte[] b, int rec)
    {
        int p = rec + U16(b, rec + 0x14), end = rec + (int)Math.Min(U32(b, rec + 0x18), (uint)recordSize);
        while (p + 24 <= end && U32(b, p) != 0xFFFFFFFF)
        {
            long n = U32(b, p + 4);
            if (n < 24 || p + n > end) yield break;
            yield return p;
            p += (int)n;
        }
    }

    void Locate()
    {
        byte[] b = new byte[4096];
        ReadDisk(0, b, 0, 4096);
        if (System.Text.Encoding.ASCII.GetString(b, 3, 8) != "NTFS    ") throw new IOException("This drive isn't NTFS.");
        sector = U16(b, 11);
        cluster = sector * (b[13] > 0x80 ? 1 << (256 - b[13]) : b[13]);
        sbyte cpr = (sbyte)b[0x40];
        recordSize = cpr > 0 ? cpr * cluster : 1 << -cpr;
        if (sector < 512 || sector > 4096 || cluster < sector || cluster > 1 << 21 || recordSize < 512 || recordSize > 65536)
            throw new IOException("The drive's layout wasn't understood.");
        byte[] r = new byte[Math.Max(recordSize, 4096)];
        ReadDisk(I64(b, 0x30) * cluster, r, 0, r.Length);
        if (!Is(r, 0) || !Mend(r, 0)) throw new IOException("The file index couldn't be read.");
        long length = 0; List<long> more = new List<long>();
        foreach (int p in Attributes(r, 0))
        {
            uint type = U32(r, p);
            if (type == 0x80 && r[p + 9] == 0 && r[p + 8] != 0) { runs.AddRange(Runs(r, p + U16(r, p + 0x20), p + (int)U32(r, p + 4), I64(r, p + 0x10))); length = I64(r, p + 0x30); }
            if (type == 0x20) more.AddRange(IndexPieces(r, p));
        }
        foreach (long rec in more)  // a very fragmented index describes the rest of itself in other records
        {
            byte[] e = new byte[recordSize];
            ReadIndexAligned(rec * recordSize, e);
            if (!Is(e, 0) || !Mend(e, 0)) throw new IOException("The file index couldn't be read.");
            foreach (int p in Attributes(e, 0))
                if (U32(e, p) == 0x80 && e[p + 9] == 0 && e[p + 8] != 0) runs.AddRange(Runs(e, p + U16(e, p + 0x20), p + (int)U32(e, p + 4), I64(e, p + 0x10)));
        }
        if (length <= 0 || length / recordSize > int.MaxValue - 100) throw new IOException("The file index couldn't be read.");
        records = (int)(length / recordSize);
    }

    List<long> IndexPieces(byte[] r, int p)
    {
        byte[] list;
        if (r[p + 8] == 0) { list = new byte[U32(r, p + 16)]; Array.Copy(r, p + U16(r, p + 20), list, 0, list.Length); }
        else
        {
            long len = I64(r, p + 0x30); if (len > 1 << 24) throw new IOException("The file index is damaged.");
            List<byte> all = new List<byte>();
            foreach (long[] run in Runs(r, p + U16(r, p + 0x20), p + (int)U32(r, p + 4), 0)) { byte[] x = new byte[run[1] * cluster]; ReadDisk(run[2] * cluster, x, 0, x.Length); all.AddRange(x); }
            list = all.GetRange(0, (int)len).ToArray();
        }
        List<long> o = new List<long>();
        for (int q = 0; q + 26 <= list.Length;)
        {
            int n = U16(list, q + 4); if (n < 26) break;
            long rec = I64(list, q + 16) & 0xFFFFFFFFFFFF;
            if (U32(list, q) == 0x80 && list[q + 6] == 0 && rec != 0 && !o.Contains(rec)) o.Add(rec);
            q += n;
        }
        return o;
    }

    void ReadIndexAligned(long at, byte[] buf)  // drives only hand out whole sectors
    {
        int unit = Math.Max(4096, buf.Length); long start = at / unit * unit; byte[] x = new byte[unit];
        ReadIndex(start, x, unit); Array.Copy(x, (int)(at - start), buf, 0, buf.Length);
    }

    // -- understanding -------------------------------------------------------------------------------------------------
    void Parse(byte[] b, int bytes, int firstRecord, Block o)
    {
        for (int at = 0; at + recordSize <= bytes; at += recordSize)
        {
            int rec = firstRecord + at / recordSize;
            if (!Is(b, at) || (U16(b, at + 0x16) & 1) == 0) continue;  // not in use
            if (!Mend(b, at)) { o.Torn.Add(rec); continue; }
            long owner = I64(b, at + 0x20) & 0xFFFFFFFFFFFF;
            bool own = owner == 0; int target = own ? rec : (int)Math.Min(owner, int.MaxValue);
            if (target >= records) continue;
            if (own) { live[rec] = 1; if ((U16(b, at + 0x16) & 2) != 0) flags[rec] |= DIR; }
            long extraStreams = 0;
            foreach (int p in Attributes(b, at))
            {
                uint type = U32(b, p); bool outside = b[p + 8] != 0; int value = p + U16(b, p + 20), nameLen = b[p + 9];
                if (type == 0x10 && !outside)  // dates and attributes
                {
                    stamp[target] = Math.Max(I64(b, value), I64(b, value + 8)) / 10000000 - 11644473600L;
                    if ((U32(b, value + 32) & 0x40000) != 0) flags[target] |= CLOUD;
                }
                else if (type == 0x30 && !outside && b[value + 65] != 2)  // a name (2 = its old 8.3 form)
                {
                    int n = b[value + 64];
                    if (value + 66 + n * 2 > p + U32(b, p + 4)) continue;
                    if (o.Used + n > o.Chars.Length) Array.Resize(ref o.Chars, o.Chars.Length * 2);
                    Buffer.BlockCopy(b, value + 66, o.Chars, o.Used * 2, n * 2);
                    long parent = I64(b, value) & 0xFFFFFFFFFFFF;
                    if (parent < records) o.Names.Add(new Name { Record = target, Parent = (int)parent, At = o.Used, Length = (byte)n });
                    o.Used += n;
                }
                else if (type == 0x80)
                {
                    long take = 0;
                    if (!outside) take = (U32(b, p + 16) + 7) & ~7;
                    else if (I64(b, p + 0x10) == 0) take = (U16(b, p + 12) & 0x80FF) != 0 ? I64(b, p + 0x40) : I64(b, p + 0x28);
                    if (nameLen == 0) { if (take != 0) o.Extra.Add(new long[] { target, 0, take }); }
                    else if (nameLen == 17 && System.Text.Encoding.Unicode.GetString(b, p + U16(b, p + 10), 34) == "WofCompressedData") { if (take != 0) o.Extra.Add(new long[] { target, 1, take }); }
                    else if (rec >= 9 || (rec < 8 && rec != 5)) extraStreams += take;
                }
                else if (type == 0xC0)  // links, cloud files, compressed system files
                {
                    uint tag = outside ? 0xA0000003 : U32(b, value);  // too long to fit here: only link targets get that long
                    if (tag == WOF) wof[target] = 1; else if ((tag & 0x20000000) != 0) flags[target] |= LINK;
                }
            }
            if (extraStreams != 0) o.Extra.Add(new long[] { target, 2, extraStreams });
        }
    }

    public void Send(Action<byte[], int> send)
    {
        Locate();
        size = new long[records]; packed = new long[records]; stamp = new long[records];
        live = new byte[records]; flags = new byte[records]; wof = new byte[records]; links = new byte[records];
        const int CHUNK = 4 << 20;
        int perChunk = CHUNK / recordSize, chunks = (records + perChunk - 1) / perChunk;
        Block[] blocks = new Block[chunks]; long total = (long)records * recordSize;
        using (SemaphoreSlim room = new SemaphoreSlim(Environment.ProcessorCount + 2))
        {
            List<Task> work = new List<Task>(); System.Collections.Concurrent.ConcurrentBag<byte[]> spare = new System.Collections.Concurrent.ConcurrentBag<byte[]>();
            for (int c = 0; c < chunks; c++)
            {
                if (stop()) throw new OperationCanceledException();
                room.Wait();
                byte[] buf; if (!spare.TryTake(out buf)) buf = new byte[CHUNK];
                long at = (long)c * CHUNK; int n = (int)Math.Min(CHUNK, total - at), whole = Math.Min(CHUNK, (n + 4095) / 4096 * 4096), k = c;
                try { ReadIndex(at, buf, whole); } catch (IOException) { if (whole == n) throw; ReadIndex(at, buf, n); }
                work.Add(Task.Run(() => { try { Block o = new Block(); Parse(buf, n, k * perChunk, o); blocks[k] = o; } finally { spare.Add(buf); room.Release(); } }));
                if (c % 16 == 0) progress(at, total);
            }
            Task.WaitAll(work.ToArray());
        }
        Block late = new Block(); byte[] one = new byte[recordSize];
        foreach (Block o in blocks) foreach (int rec in o.Torn)
        {
            int before = late.Torn.Count;
            for (int tries = 0; tries < 8; tries++)
            {
                late.Torn.RemoveRange(before, late.Torn.Count - before);
                ReadIndexAligned((long)rec * recordSize, one); Parse(one, recordSize, rec, late);
                if (late.Torn.Count == before) break;
                Thread.Sleep(25);
            }
        }
        Bad = late.Torn.Count; Array.Resize(ref blocks, chunks + 1); blocks[chunks] = late;
        long[] streams = new long[records];
        foreach (Block o in blocks)
        {
            foreach (long[] x in o.Extra) { int r = (int)x[0]; if (x[1] == 0) size[r] = Math.Max(size[r], x[2]); else if (x[1] == 1) packed[r] = x[2]; else streams[r] += x[2]; }
        }
        Write(blocks, streams, send);
    }

    // Children of a folder side by side, folders before what is in them: exactly the order Disk View keeps them in.
    void Write(Block[] blocks, long[] streams, Action<byte[], int> send)
    {
        int[] start = new int[records + 1]; int names = 0;
        foreach (Block o in blocks) foreach (Name n in o.Names) if (live[n.Record] != 0) { start[n.Parent + 1]++; names++; if (links[n.Record] < 255) links[n.Record]++; }
        for (int i = 0; i < records; i++) start[i + 1] += start[i];
        Name[] sorted = new Name[names]; int[] from = new int[names]; int[] next = (int[])start.Clone();
        for (int k = 0; k < blocks.Length; k++) foreach (Name n in blocks[k].Names) if (live[n.Record] != 0) { int at = next[n.Parent]++; sorted[at] = n; from[at] = k; }

        int count = 1, head = 0; int[] order = new int[names + 1], where = new int[names + 1];
        int[] parent = new int[names + 1], first = new int[names + 1], kids = new int[names + 1]; long[] sizes = new long[names + 1], stamps = new long[names + 1], ids = new long[names + 1];
        byte[] fl = new byte[names + 1]; bool[] seen = new bool[records]; char[] text = new char[1 << 20]; int used = 0; long files = 0;
        where[0] = 5; parent[0] = -1; fl[0] = DIR; seen[5] = true;
        for (; head < count; head++)
        {
            int rec = where[head]; if ((fl[head] & DIR) == 0 || (fl[head] & (LINK | CLOUD)) != 0) continue;
            int begin = count;
            for (int j = start[rec]; j < start[rec + 1]; j++)
            {
                Name n = sorted[j]; int r = n.Record; bool dir = (flags[r] & DIR) != 0;
                if (r == 5) continue;  // the drive lists itself
                if (dir) { if (seen[r]) continue; seen[r] = true; }
                byte f = (byte)(flags[r] & (dir ? DIR | LINK | CLOUD : LINK)); long s = 0;
                if (!dir && (f & LINK) == 0) { s = wof[r] != 0 ? size[r] + packed[r] : size[r]; if (r < 24 && r != 8 || rec == 11) s += streams[r]; }
                parent[count] = head; fl[count] = f; sizes[count] = s; stamps[count] = dir ? 0 : Math.Max(0, stamp[r]);
                ids[count] = !dir && links[r] > 1 ? r : 0; where[count] = r;
                if (used + n.Length + 1 > text.Length) Array.Resize(ref text, text.Length * 2);
                text[used++] = '\0'; Array.Copy(blocks[from[j]].Chars, n.At, text, used, n.Length); used += n.Length;
                if (!dir) files++;
                count++;
            }
            first[head] = count > begin ? begin : 0; kids[head] = count - begin;
        }
        Orphans = names - count;  // the drive's own name isn't one
        Column(send, new long[] { count, (long)used * 2, files, Bad, Orphans, records }, 6, 8);
        Column(send, text, used, 2); Column(send, parent, count, 4); Column(send, sizes, count, 8); Column(send, stamps, count, 8);
        Column(send, fl, count, 1); Column(send, first, count, 4); Column(send, kids, count, 4); Column(send, ids, count, 8);
    }

    static void Column(Action<byte[], int> send, Array a, int n, int width)
    {
        byte[] b = new byte[1 << 20]; long all = (long)n * width;
        for (long at = 0; at < all; at += b.Length)
        {
            int take = (int)Math.Min(b.Length, all - at);
            if (width == 2) Buffer.BlockCopy(a, (int)at, b, 0, take);
            else
            {
                GCHandle h = GCHandle.Alloc(a, GCHandleType.Pinned);
                try { Marshal.Copy(new IntPtr(h.AddrOfPinnedObject().ToInt64() + at), b, 0, take); } finally { h.Free(); }
            }
            send(b, take);
        }
    }
}

static class Program
{
    static int Main(string[] args)
    {
        Stream outside = null; bool gone = false; object gate = new object();
        // Each message: 1 letter, 4 bytes length, data. P = progress, D = data, E = error, K = complete.
        Action<char, byte[], int> say = (kind, b, n) => { lock (gate) { outside.WriteByte((byte)kind); outside.Write(BitConverter.GetBytes(n), 0, 4); outside.Write(b, 0, n); } };
        try
        {
            if (args.Length != 2) return 2;
            if (!args[1].StartsWith("DiskView-") || args[1].IndexOfAny(new[] { '\\', '/' }) >= 0) return 2;
#if TEST
            string source = args[0];  // test build only, never shipped: reads a disk image instead of a drive
#else
            if (args[0].Length != 1 || args[0][0] < 'A' || args[0][0] > 'Z') return 2;
            string source = @"\\.\" + args[0] + ":";
#endif
            NamedPipeClientStream pipe = new NamedPipeClientStream(".", args[1], PipeDirection.Out, PipeOptions.None, System.Security.Principal.TokenImpersonationLevel.Anonymous);
            pipe.Connect(5000); outside = pipe;
            using (Stream disk = Native.OpenForReading(source))
            {
                Index index = new Index(disk, () => gone, (done, all) => { try { byte[] b = new byte[16]; BitConverter.GetBytes(done).CopyTo(b, 0); BitConverter.GetBytes(all).CopyTo(b, 8); say('P', b, 16); } catch (IOException) { gone = true; } });
                index.Send((b, n) => say('D', b, n));
            }
            say('K', new byte[0], 0); outside.Flush();
            return 0;
        }
        catch (Exception e)
        {
            Exception why = e is AggregateException ? ((AggregateException)e).GetBaseException() : e;
            try { byte[] t = System.Text.Encoding.UTF8.GetBytes(why.Message); say('E', t, t.Length); outside.Flush(); } catch { }
            return 1;
        }
        finally { if (outside != null) try { outside.Dispose(); } catch { } }
    }
}
