# Implantação Linux (Oracle Cloud ou outra VPS)

**Não foi executada nesta VPS.** O agente local com OCI/SSH deve primeiro identificar instância, sistema operacional, usuário SSH, espaço, portas e serviços existentes. Não recriar a VM. Não expor a porta do painel publicamente.

1. No computador autorizado, identifique a VPS existente via OCI CLI e confirme o acesso SSH. Não copie chaves privadas para o repositório.
2. Na VPS, confira Python 3.11+, systemd, Git, espaço, memória e se 127.0.0.1:18765 está livre (ou é a própria instalação JobFinder). Em Ubuntu ARM64 ou x86_64, o projeto não requer dependências Python externas.
3. Para uma instalação limpa, clone uma cópia temporária do repositório e execute o instalador:

    git clone https://github.com/wilsonsantaluz/JobFinder.git /tmp/jobfinder-install
    cd /tmp/jobfinder-install
    sudo bash deploy/install.sh

O instalador cria/atualiza /opt/jobfinder e /var/lib/jobfinder, executa testes antes de instalar serviços, inicializa o SQLite sem apagar a base, instala dois serviços systemd e testa o health check. Se houver checkout local modificado, origem diferente ou atualização não fast-forward, aborta. Não modifica Nginx/Caddy, firewall, DNS, FoodSystem ou wrluz.com.

## Acesso ao painel

No computador local, com a mesma credencial SSH já configurada:

    ssh -N -L 18765:127.0.0.1:18765 USUARIO@VPS

Abra http://localhost:18765. O painel está vinculado somente ao loopback, não tem login próprio e não deve ser publicado diretamente. Se desejar acesso via subdomínio futuramente, configure no proxy existente HTTPS e autenticação real com autorização do proprietário.

## Operação e verificação

    sudo systemctl status jobfinder-catalog jobfinder-dashboard --no-pager
    sudo journalctl -u jobfinder-catalog -n 80 --no-pager
    sudo journalctl -u jobfinder-dashboard -n 80 --no-pager
    sudo -u jobfinder env PYTHONPATH=/opt/jobfinder python3 -m jobfinder catalog --db /var/lib/jobfinder/jobfinder.sqlite3 status

Confirme status dos serviços, resposta do health check e a primeira rodada. A coleta pode demorar conforme o número de empresas e limites por host. Erros de fonte permanecem na fila de retry; não reportar vagas como confirmadas por simples existência.

## Parar sem apagar dados

    sudo systemctl stop jobfinder-catalog jobfinder-dashboard

Não remover a base SQLite; ela é o conhecimento acumulado. Para backups consistentes com serviço ativo, usar a API SQLite backup (não copiar apenas o arquivo .sqlite3 enquanto WAL estiver ativo).
