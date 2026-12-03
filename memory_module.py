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

    # def run(self):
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
        limit = RT_TOTAL_FRAMES if process.is_real_time() else USER_TOTAL_FRAMES
        return 0 < process.workset_size <= limit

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
            process.is_real_time()
            and self.rt_used_frames + process.workset_size <= RT_TOTAL_FRAMES
        ):
            self.rt_used_frames += process.workset_size
            return True
        elif (
            not process.is_real_time()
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

    def count_page_faults(self, process: Process, references: list[int]) -> int:
        """Conta as faltas de página da string de referência do processo.
        A substituição é local e LRU: o processo só usa os frames do próprio
        conjunto de trabalho, e a vítima é a página referenciada há mais tempo.
        A primeira página da string já começa residente. Essa pré-carga não
        conta como falta, e a primeira referência a ela é um acerto.
        Args:
            process: Processo que terminou e cuja string será avaliada.
            references: Páginas acessadas, na ordem do arquivo de entrada.
        Returns:
            Quantidade de faltas de página. Zero se a string é vazia.
        Raises:
            ValueError: Se a string não é vazia e o conjunto de trabalho não
                tem frame para a página pré-carregada.
        """
        if not references:
            return 0
        if process.workset_size < 1:
            raise ValueError(
                "Conjunto de trabalho sem frames não comporta "
                "a página pré-carregada."
            )

        resident: list[int] = [references[0]]
        faults = 0
        for page in references:
            if page in resident:
                resident.remove(page)
                resident.append(page)
                continue
            faults += 1
            if len(resident) == process.workset_size:
                resident.pop(0)
            resident.append(page)
        return faults
