"""Bounded offline rendering. One browser and one encoder per active chunk."""

import os
import shutil
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from time import monotonic


def concurrency(jobs, count):
    if jobs is not None and jobs < 1:
        raise ValueError("jobs must be positive")
    # Chromium also uses software raster threads. Leave room for ffmpeg and
    # avoid launching one copy of the model for every logical CPU.
    default = max(1, min(2, (os.process_cpu_count() or 1) // 4))
    return min(count, jobs or default)


def clock(seconds):
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes:02}:{seconds:02}"


class ExportPool:
    def __init__(self, label, sizes, jobs, progress):
        self.label = label
        self.sizes = sizes
        self.total = sum(sizes)
        self.jobs = concurrency(jobs, len(sizes))
        self.active = {}
        self.done = self.saved = self.reused = self.skipped = 0
        self.lock = threading.Lock()
        self.stop = False
        self.children = set()
        self.progress = progress
        self.tty = progress == "auto" and sys.stderr.isatty()
        self.then = monotonic()
        self.last = 0

    def display(self, event=""):
        if self.progress == "off":
            return
        now = monotonic()
        if not event and now - self.last < (0.5 if self.tty else 5):
            return
        self.last = now
        elapsed = now - self.then
        frames = self.saved + sum(self.active.values())
        rate = (frames - self.skipped) / max(elapsed, 0.001)
        eta = clock((self.total - frames) / rate) if rate else "--:--"
        if frames == self.total:
            eta = "00:00"
        line = (
            f"{self.label} {frames * 100 / self.total:5.1f}% {frames}/{self.total} frames"
            f" | chunks {self.done}/{len(self.sizes)} running {len(self.active)}/{self.jobs}"
            f" reuse {self.reused} | {rate:.1f} fps {clock(elapsed)} ETA {eta} {event}"
        )
        if self.tty:
            columns = shutil.get_terminal_size().columns
            if len(line) >= columns:
                line = (
                    f"{frames * 100 / self.total:5.1f}% {frames}/{self.total}"
                    f" chunks {self.done}/{len(self.sizes)} +{len(self.active)}"
                    f" reuse {self.reused} {rate:.1f} fps ETA {eta}"
                )
            line = "\r\033[2K" + line[: max(1, columns - 1)]
        print(line.rstrip(), file=sys.stderr, end="" if self.tty else "\n", flush=True)

    @contextmanager
    def process(self, cmd, **kwargs):
        with self.lock:
            if self.stop:
                raise RuntimeError("Export cancelled")
            child = subprocess.Popen(cmd, **kwargs)
            self.children.add(child)
        try:
            with child:
                try:
                    yield child
                finally:
                    if child.poll() is None:
                        child.terminate()
                        try:
                            child.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            child.kill()
        finally:
            with self.lock:
                self.children.remove(child)

    def frame(self, index, count):
        with self.lock:
            # A completed chunk is counted only after probing all its streams.
            self.active[index] = min(count, self.sizes[index] - 1)
            self.display()

    def run(self, work):
        def task(index):
            with self.lock:
                if self.stop:
                    return
                self.active[index] = 0
                self.display()
            result, cached = work(index)
            with self.lock:
                del self.active[index]
                self.saved += self.sizes[index]
                self.done += 1
                if cached:
                    self.reused += 1
                    self.skipped += self.sizes[index]
                self.display(f"{'reuse' if cached else 'saved'} #{index + 1}")
            return result

        self.display("render")
        pool = ThreadPoolExecutor(max_workers=self.jobs)
        try:
            jobs = [pool.submit(task, i) for i in range(len(self.sizes))]
            # Surface a failed later chunk immediately, but mux in chart order.
            for job in as_completed(jobs):
                job.result()
            return [job.result() for job in jobs]
        except BaseException:
            with self.lock:
                self.stop = True
                self.display("interrupted, validated chunks retained")
                for process in self.children:
                    process.terminate()
            raise
        finally:
            pool.shutdown(wait=True, cancel_futures=True)
            if self.tty:
                print(file=sys.stderr)
