from dataclasses import dataclass

from constants import RT_TOTAL_FRAMES, USER_TOTAL_FRAMES
from process_module import Process


@dataclass
class MemoryManager:
    """Controla a memória principal de 20 frames, dividida em duas áreas.
    Há 8 frames reservados aos processos de tempo real e 12 aos de usuário.
    Nenhuma área empresta frames à outra. A reserva acontece na admissão do
    processo, e a substituição de páginas é local, de modo que cada processo
    só usa os próprios frames.
    Atributos:
        rt_used_frames: Frames reservados na área de tempo real.
        user_used_frames: Frames reservados na área de usuário.
    """
    rt_used_frames: int = 0
    user_used_frames: int = 0

    #def run(self):
    #    print("Running memory manager")

    def total_frames_check(self, process: Process) -> bool:
        """Verifica se o pedido do processo pode ser atendido algum dia.
        Compara o conjunto de trabalho com o tamanho total da área do
        processo, sem olhar quantos frames estão em uso, e não altera nenhum
        contador. Um pedido que falha nunca será atendido, mesmo com a
        área vazia.
        Args:
            process: Processo que está chegando.
        Returns:
            True se o conjunto de trabalho tem pelo menos 1 frame e cabe na
            área do processo. False se é zero ou maior que a área.
        """
        if process.workset_size == 0:
            return False

        if process.priority == 0 and process.workset_size > RT_TOTAL_FRAMES:
            return False

        if process.priority > 0 and process.workset_size > USER_TOTAL_FRAMES:
            return False

        return True

    def allocate(self, process: Process) -> bool:
        """Reserva os frames do conjunto de trabalho na área do processo.
        Processos de tempo real usam apenas a área de tempo real, e os de
        usuário apenas a de usuário. Se não houver espaço livre suficiente na
        área, nada é reservado.
        Args:
            process: Processo que está sendo admitido.
        Returns:
            True se os frames foram reservados, False se faltou espaço.
        """
        if (
            process.priority == 0
            and self.rt_used_frames + process.workset_size <= RT_TOTAL_FRAMES
        ):
            self.rt_used_frames += process.workset_size
            return True
        elif (
            process.priority > 0
            and self.user_used_frames + process.workset_size <= USER_TOTAL_FRAMES
        ):
            self.user_used_frames += process.workset_size
            return True

        return False

    def release(self, process: Process) -> None:
        """Devolve à área do processo os frames reservados na admissão.
        Args:
            process: Processo que terminou a execução.
        Raises:
            ValueError: Se a área tem menos frames em uso do que o processo
                devolveria, o que indica uma liberação repetida ou de um
                processo que nunca foi admitido.
        """
        if process.priority == 0:
            if self.rt_used_frames < process.workset_size:
                raise ValueError("Tenta liberar mais do que está em uso.")
            self.rt_used_frames -= process.workset_size
        else:
            if self.user_used_frames < process.workset_size:
                raise ValueError("Tenta liberar mais do que está em uso.")
            self.user_used_frames -= process.workset_size

    def count_page_faults(self, page_list: list[int], workset_size: int) -> int:
        """Conta as faltas de página de um processo com substituição LRU local.
        Os frames são só do processo: a lista de páginas carregadas é criada
        a cada chamada e guarda as páginas da menos para a mais recentemente
        usada. Sem espaço, sai a primeira da lista. A primeira página é
        pré-carregada, então a primeira referência não conta como falta.
        Args:
            page_list: String de referência de páginas do processo, na ordem.
            workset_size: Quantidade de frames do processo, no mínimo 1.
        Returns:
            Número de faltas de página.
        """
        loaded_pages = []
        faults = 0

        for pos, page in enumerate(page_list):
            if page in loaded_pages:
                loaded_pages.remove(page)
            else:
                if pos > 0:
                    faults += 1
                if len(loaded_pages) == workset_size:
                    loaded_pages.pop(0)
            loaded_pages.append(page)
        
        return faults