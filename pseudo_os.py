import sys

from files_module import FilesManager
from input import read_input
from memory_module import MemoryManager
from process_module import Process, ProcessState
from queues_module import QueuesManager
from resources_module import IoManager


class PseudoOs:
    def __init__(self, processes: str, operations: str, strings: str):
        self.context = read_input(processes, operations, strings)
        self.queues = QueuesManager(self.context)
        self.files = FilesManager()
        self.io = IoManager()
        self.memory = MemoryManager()
        
        self.page_faults: dict[int, int] = {}
        self.clock = 0

    def run(self) -> None:
        current_process: Process | None = None

        while current_process is not None or not self.queues.is_finished():
            self.queues.tick(self.clock)

            while current_process is None:
                candidate = self.queues.next_process()
                if candidate is None:
                    break
                if self._can_dispatch(candidate):
                    current_process = candidate

            if current_process is not None:
                finished = self._run_instruction(current_process)

                if finished:
                    self._finish(current_process)
                    current_process = None
                elif current_process.priority != 0:
                    self.queues.requeue(current_process, self.clock)
                    current_process = None

            self.clock += 1
        
        self._page_fault_announce(self.page_faults)

    def _can_dispatch(self, process: Process) -> bool:
        if process.instructions_run > 0:
            return True
        if not self.io.allocate(process):
            process.state = ProcessState.Blocked
            return False
        self._announce(process)
        return True

    def _announce(self, process: Process) -> None:
        print("dispatcher => ")
        print(f"    PID: {process.pid}")
        print(f"    frames: {process.workset_size}")
        print(f"    priority: {process.priority}")
        print(f"    time: {process.process_time}")
        print(f"    printers: {int(process.printer_req)}")
        print(f"    scanners: {int(process.scanner_req)}")
        print(f"    modems: {int(process.modem_req)}")
        print(f"    drives: {int(process.sata_req)}")
        print(f"process {process.pid} =>")
        print(f"P{process.pid} STARTED")
        process.state = ProcessState.Ready

    def _page_fault_announce(self, page_faults: dict[int, int]) -> None:
        print("Número de Faltas de Páginas por processo:")
        for process, faults in sorted(page_faults.items()):
            print(f"P{process} = {faults} faltas de páginas")

    def _run_instruction(self, process: Process) -> bool:
        process.instructions_run += 1
        print(f"P{process.pid} instruction {process.instructions_run}")

        process.remaining_time -= 1
        return process.remaining_time == 0

    def _finish(self, process: Process) -> None:
        print(f"P{process.pid} return SIGINT")
        awakes = self.io.release(process)
        for pid in awakes:
            self.queues.unblock(pid, self.clock)

        process_pages = self.context.page_requests[process.pid]
        self.page_faults[process.pid] = \
            self.memory.count_page_faults(process_pages, process.workset_size)

if __name__ == "__main__":
    argc = len(sys.argv) - 1

    if argc < 3:
        print("You need to pass 3 files on this order:")
        print(
            "python pseudo_os.py <process infos> <file operations> <page ref strings>"
        )
        sys.exit(1)

    processes = sys.argv[1]
    operations = sys.argv[2]
    strings = sys.argv[3]

    os = PseudoOs(processes, operations, strings)

    os.run()