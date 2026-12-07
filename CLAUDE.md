# Instruções para assistentes de IA neste repositório

## Regra principal: não implemente o código dos algoritmos

Este é um trabalho em grupo da disciplina de Fundamentos de Sistemas Operacionais (FSO) da UnB (ver `README.md` e `Implementacao_FSO.pdf`). O relatório final exige **"Indicar o uso de IA e a ferramenta usada"**, e a entrega inclui apresentação oral obrigatória onde todos os integrantes do grupo precisam explicar o código. Por isso:

- **Não escreva a implementação dos algoritmos centrais** nos módulos `queues_module`, `process_module`, `memory_module`, `resources_module`, `files_module` — mesmo que pareça óbvio, pequeno ou "só um detalhe" — a menos que um integrante peça **explicitamente** para você escrever ou editar esse código.
- Se o pedido for "verificar", "revisar", "analisar", "conferir" ou "o que você acha disso": leia, teste, reporte problemas. **Não edite os arquivos** a menos que peçam explicitamente para corrigir/alterar algo.
- Perguntas de design, dúvidas conceituais, explicações de teoria de SO e ajuda para interpretar a especificação são sempre bem-vindas e **não** contam como "implementar" — isso é incentivado.
- Se não estiver claro se o pedido é "me ajuda a pensar" ou "implementa pra mim", pergunte antes de escrever código.
- Essa regra vale para qualquer integrante do grupo usando qualquer ferramenta de IA neste repositório, não só quem a escreveu — o objetivo é não comprometer a nota do grupo nem a capacidade de qualquer integrante de defender o código na apresentação oral.

## Regras do trabalho confirmadas com a professora (pessoalmente, 2026-11-16)

Fonte: especificação em `Implementacao_FSO.pdf` + esclarecimentos confirmados em sala com a Profa. Aletéia Patrícia Favacho de Araújo. Essas respostas resolvem ambiguidades da especificação — não precisam ser reabertas sem um motivo novo e concreto.

- **Threads não são obrigatórias.** Uma simulação sequencial (single-threaded) é aceita como solução correta.
- **O quantum de 1ms pode ser tempo lógico/discreto** (1 tick = 1 quantum = 1 unidade de `process_time`), não precisa ser tempo real (wall-clock).
- **As 3 saídas são separadas**: simulação de processos, operações de arquivo e paginação/referência de páginas não são intercaladas num único stream de output.
- **Sincronização arquivo ↔ processo**: uma operação de arquivo agendada para um processo não pode executar se esse processo já tiver terminado. É necessário checar o estado do processo antes de executar a operação.
- **Memória é controlada na admissão**: um processo precisa conseguir alocar seu espaço de trabalho (`workset_size` frames) **no momento da admissão**, e deve bloquear — não entrar no escalonamento — se não houver memória livre suficiente.
- **Deleção de arquivos já alocados só pode ser feita por processos de tempo real** (prioridade 0).

### Confirmado com a professora em 2026-11-30

- **Alocação de E/S é tudo ou nada**: um processo só obtém recursos de E/S quando consegue obter **todos** os que pediu de uma vez (estilo jantar dos filósofos). Nunca segura parte dos recursos enquanto espera. Isso **substitui** a decisão anterior de posse-e-espera com ordem global. Detalhes do design na seção de arquitetura abaixo. O documento "Gerenciador de E/S: migração para alocação tudo ou nada" descreve a versão com semáforos privados, que foi substituída.

## Decisões de arquitetura do grupo (design interno, não confirmado pela professora — mas já debatido a fundo, não reabrir sem motivo novo)

- Escalonamento multinível: 1 fila FIFO não-preemptiva de tempo real (prioridade 0) + 3 filas de usuário (prioridades 1-3), com rebaixamento ao esgotar o quantum e promoção por aging (anti-starvation).
- `resources_module` (alocação **tudo ou nada**, ver confirmação de 2026-11-30; design revisto pelo grupo em 2026-11-30, substituindo os semáforos privados por processo):
  - **Semáforos de recurso** (um por `Resource`, capacidades do enunciado 2/1/1/2): só contam unidades. Usam `try_down()` (não enfileira ninguém) e `up()`. Nunca guardam `pid`.
  - **Semáforo de sincronização** (um só no `IoManager`, valor inicial 0): sua fila é a fila global de bloqueio, em ordem de chegada. O processo bloqueia nele com `down(pid)`. Como a liberação atende também quem não é o primeiro da fila, o acordar é feito retirando o `pid` da fila com `remove(pid)`, e não com `up()`. O contador fica sempre em 0.
  - **Estado auxiliar**: pedido pendente de cada `pid` bloqueado e mapa de recursos alocados por `pid`, para liberar tudo na terminação.
  - `allocate`: processo de tempo real, com pedido vazio **ou que já possui os recursos** (acordado pelo `release`) retorna verdadeiro direto. Senão, se o pedido cabe inteiro **e não divide nenhum recurso com os pedidos de quem já espera**, pega tudo; caso contrário não pega **nada**, guarda o pedido e bloqueia no semáforo de sincronização.
  - `release` (só na terminação, nunca na preempção por quantum): devolve as unidades e percorre os bloqueados **uma vez**, em ordem de chegada. Atende quem tem o pedido inteiro livre e não divide recurso com um bloqueado anterior que continuou esperando; quem continua esperando **reserva** os recursos que pediu. **Aloca primeiro e acorda depois**, retornando os `pid`s acordados para o despachante reinserir nas filas de pronto com `waiting_since` atualizado.
  - `sync.py`: o wrapper `Semaphore` usa um contador inteiro próprio e uma fila de `pid`s (**sem `BoundedSemaphore`** nem `threading`). `down(pid)` decrementa se o contador for positivo, senão enfileira; `try_down()` faz o mesmo sem enfileirar; `up()` entrega direto ao primeiro da fila **sem incrementar**, e só incrementa com a fila vazia; `value()` consulta o contador; há ainda uma consulta do primeiro da fila sem removê-lo e `remove(pid)`, que retira um `pid` do meio da fila. Perde-se o erro automático ao liberar além da capacidade.
  - **Sem deadlock** porque ninguém segura recursos esperando outros. **Política contra starvation: fila com reservas** (implementação atual, vinda da branch `io2`): quem espera reserva os recursos que pediu, e um recém-chegado só passa se o pedido couber e não dividir nenhum recurso com os reservados. Isso evita o *head-of-line blocking* do FIFO estrito (recurso livre parado por causa de um pedido que não cabe) sem deixar quem chegou depois ultrapassar quem precisa do mesmo recurso. O argumento depende de cada pedido caber na capacidade total (≤ 1 unidade de cada tipo, capacidades ≥ 1) e precisa ser escrito no relatório. O FIFO estrito foi a primeira escolha do grupo e é a alternativa mais simples de explicar. Alternativas descartadas: ordem global com posse-e-espera (viola a regra confirmada) e rollback em falha parcial.
- Recursos de E/S são alocados no **primeiro despacho** do processo (primeiro turno de CPU), não na admissão — diferente da regra de memória acima, que é na admissão. Raciocínio: posse de recurso deve estar ligada à execução (Tanenbaum), não à mera existência do processo na fila.
- **Bloqueio por memória na admissão**: há **duas filas de espera por memória**, uma por área (`arrived_rt_queue` para prioridade 0 e `arrived_user_queue` para as demais), e cada uma é FIFO estrito, o que evita starvation dentro da área. Em `_update_arrived` olha-se a cabeça da fila **sem remover**: se `total_frames_check` disser que o pedido nunca caberá (`workset_size` igual a 0 ou maior que a área), remove, avisa e marca `Finished` (o processo não roda e não entra no resumo de faltas); se `mem_allocate` aceitar, remove, marca Ready e roteia; se recusar, para o laço daquela fila e tenta de novo no próximo tick. Uma fila bloqueada não impede a outra. Não há hook de liberação: `_finish` chama `memory.release` e o tick seguinte admite (consulta periódica). O `QueuesManager` recebe só as duas funções (`mem_allocate` e `total_frames_check`, tipo `Callable[[Process], bool]`), não o `MemoryManager`, e por isso o `MemoryManager` é criado antes dele em `PseudoOs`.
- **Ordem de PIDs**: os `pid`s seguem a ordem das linhas do arquivo de processos (atribuídos antes de ordenar por `start_time`).
- **Operações de arquivo (executadas depois da simulação, como as páginas)**: as operações **não** são sincronizadas com o escalonamento. `run()` termina a simulação de processos e só então chama `_run_file_operations`, que percorre as operações **na ordem do arquivo de operações** (não na ordem de escalonamento) e registra o resultado de cada uma. A regra da professora (não executar operação de processo que já terminou) é aplicada assim: (1) se o processo não existe ou não chegou a rodar (`Process.successful()` é falso: `Finished` com `instructions_run > 0` é o que conta), a operação falha. Um processo válido sempre acaba rodando, então quem não rodou foi rejeitado na admissão por memória, que o marca como `Finished` sem executar nenhuma instrução. (2) Cada processo executa no máximo uma operação por instrução, na ordem em que as suas operações aparecem no arquivo. Se a operação de número k do pid (contando só as dele) excede o `process_time`, ela falha com "já terminou". Falhas do próprio sistema de arquivos (sem espaço, arquivo inexistente ou já existente, sem permissão) ainda consomem a vez do processo. Não há bloqueio nem dependência do tick. O invariante "todo processo válido roda" depende do argumento de ausência de deadlock de E/S, que vai para o relatório.
- **Despachante (implementado)**: candidato que falha em `io.allocate` fica `Blocked` (continua na `pcb_table`, fora das filas de pronto) e o despachante tenta o próximo no mesmo tick. `_finish` libera E/S, reinsere os acordados com `unblock`, libera a memória e registra as faltas de página. O processo acordado já tem os recursos, e `allocate` o aprova sem pegar nada novo.
- **Filas de bloqueio (`resources_module`, e `memory_module`) guardam `pid: int`, não o objeto `Process`** — evita import circular entre `resources_module`/`memory_module` e `process_module`. Consequência: a **tabela central de processos** (`pid -> Process`) é a dona de todo `Process`; as filas (pronto, espera de E/S, admissão) são só referências sobre quem está em qual estado. Hoje ela mora em `QueuesManager.pcb_table`. Quem libera recurso/memória resolve `pid -> Process` nessa tabela antes de devolver o processo à fila de pronto certa.

## Pendências (atualizado em 2026-12-07)

**Já implementado e testado nas branches atuais:** `sync.py` com contador próprio; `IoManager` tudo ou nada com reservas; despachante com bloqueio por E/S; admissão por memória com fila por área e recusa de pedidos impossíveis; `release` de memória no `_finish`; contagem de faltas de página (LRU local, pré-carga de 1 página) e resumo ordenado por pid. O exemplo da especificação dá 7 e 15 faltas. Operações de arquivo executadas ao final da simulação (ver arquitetura acima).

**`memory_module.py` e entrada**
- `page_requests` com menos linhas que processos dá `IndexError` no `_finish`, e linhas em branco do arquivo de strings são descartadas e deslocam os índices. Decidir o comportamento (zero faltas ou aviso).
- `count_page_faults` ainda não se protege de `workset_size` 0 (hoje inalcançável, porque a admissão recusa). Decidir se vale uma defesa na própria função.
- Decidir se o processo recusado na admissão ganha uma linha no resumo de faltas. Hoje só há o aviso na hora da recusa, e o `TODO` em `_update_arrived` ainda está no código.

**`pseudo_os.py`**
- Saídas separadas (confirmado em 2026-11-16): o resumo de faltas ainda sai no mesmo fluxo da simulação.
- Término: `is_finished()` não olha a lista de espera de E/S. Hoje é seguro porque quem segura os recursos está rodando ou pronto, mas o argumento precisa ser escrito, e vale uma verificação explícita para bloqueados sem nada rodando.

**Operações de arquivo (`pseudo_os.py`)**
- A numeração das operações no resultado começa em 0 (`enumerate` sem o início em 1), mas o enunciado numera a partir de 1. Ajustar.
- A mensagem "O processo N não existe" também aparece para processo rejeitado na admissão. Decidir se aceita a imprecisão ou usa "não existe ou foi rejeitado".
- Remover imports sem uso (`queues_module` e `deque`) e anotar `-> None` nas funções novas.

**Testes e relatório**
- Testes automatizados: limites das áreas (8 e 12 exatos), `release` sem alocação, recusa de 0 e de 13 frames, processo de tempo real bloqueado enquanto um de usuário é admitido, e os cenários de E/S.
- Relatório: argumento de corretude de E/S (exclusão mútua, sem deadlock, sem perda de despertar, sem starvation), premissa de que cada pedido cabe na capacidade, política de admissão (FIFO por área) e a razão de a memória usar consulta periódica, e a declaração de uso de IA.
- Atualizar este arquivo quando o grupo decidir mais alguma política.
