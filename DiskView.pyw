import multiprocessing

if __name__ == "__main__":  # the scan's helper processes import this file too
    multiprocessing.freeze_support()
    from diskview.__main__ import start
    start()
