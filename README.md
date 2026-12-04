# Vai da Gente

Aplicativo web para solicitar corridas de carro ou moto em Miranda (MS). O passageiro informa origem, destino e um ponto de referência opcional. Pode pedir uma corrida na hora ou agendar a ida e a volta com veículos diferentes. A volta usa o trajeto inverso da ida.

## Executar

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn painel.app:app --host 127.0.0.1 --port 3000
```

Abra http://localhost:3000 para ver o formulário de passageiros. A rota `/painel` precisa da configuração descrita abaixo. Para testar o painel em HTTP local, use `VAI_COOKIE_SECURE=0` somente nesse ambiente.

## Motoristas, viagens e créditos

- O motorista pode usar **Cadastrar-me como motorista** na entrada do painel. Ele informa nome, usuário, WhatsApp, veículo e senha, e pode entrar para acompanhar a solicitação.
- Em **Motoristas**, o administrador aprova ou recusa os pedidos de cadastro. A aprovação libera o painel do motorista. A administração também pode criar motoristas diretamente com senha temporária e cadastrar os pacotes com quantidade de créditos e preço.
- No painel liberado, o motorista escolhe o pacote e recebe o valor e a chave Pix. Ele paga pelo banco e informa a referência do comprovante ao atendimento. Motoristas cadastrados diretamente pela equipe trocam a senha temporária no primeiro acesso.
- O administrador confere o extrato, registra a referência bancária e confirma o valor recebido. O saldo é atualizado uma vez por compra.
- Em **Motoristas**, o administrador pode suspender e reativar o acesso de um motorista aprovado. A suspensão encerra as sessões dele e exige que as viagens atribuídas sejam concluídas ou canceladas antes. Cada motorista pode ter até 3 pedidos de compra aguardando pagamento.
- O atendimento continua recebendo os pedidos no WhatsApp. O administrador registra e atribui um trecho por vez. Cada trecho reserva um crédito. Concluir desconta o crédito; cancelar libera a reserva.

```mermaid
erDiagram
    USUARIO ||--o{ SESSAO : autentica
    MOTORISTA ||--o{ COMPRA : solicita
    PACOTE ||--o{ COMPRA : define
    MOTORISTA ||--o{ VIAGEM : recebe
    COMPRA ||--o| MOVIMENTACAO : credita
    VIAGEM ||--o| MOVIMENTACAO : debita
```

[Visão do fluxo de operação](docs/visao-operacao.md)

Capturas com dados de teste. [Painel do motorista](docs/painel-motorista.webp) · [Painel da administração](docs/painel-administracao.webp)

## Publicar no EasyPanel

1. Use o serviço existente `vai-da-gente`. A fonte **Git** usa `https://github.com/marcosgisele2203-art/vai-da-gente.git`, branch `main` e caminho de build `/`. Use **Dockerfile** com o caminho `Dockerfile`.
2. Em **Domains**, mantenha o protocolo interno **HTTP**, porta **80**, e HTTPS no domínio público.
3. Para habilitar o painel, adicione em **Storage** um **Volume** persistente montado em `/data`. Mantenha uma única réplica e configure backups do volume. O formulário do passageiro também roda sozinho quando `VAI_DB` está vazio.
4. Em **Environment**, configure as variáveis abaixo e clique em **Deploy**. Abra o domínio com o caminho `/painel` para entrar.
5. Após a criação do administrador, retire `VAI_ADMIN_PASSWORD` do ambiente e faça um novo deploy. O cadastro permanece no volume.

| Variável | Valor |
| --- | --- |
| `VAI_DB` | `/data/vai-da-gente.sqlite3` |
| `VAI_ADMIN_USERNAME` | Usuário do primeiro administrador (por exemplo `admin`) |
| `VAI_ADMIN_PASSWORD` | Senha inicial com 12 a 128 caracteres. Necessária na primeira inicialização. |
| `VAI_ADMIN_TOTP_SECRET` | Chave Base32 de pelo menos 32 caracteres. Use a mesma chave no autenticador com 6 dígitos e intervalo de 30 segundos. |
| `VAI_PIX_KEY` | Chave Pix comercial. Deixe vazia até decidir abrir as compras. |

O limite de tentativas de login e de cadastro usa o endereço do cliente repassado pelo proxy do EasyPanel. O Dockerfile confia nesse repasse quando ele vem da rede interna (`FORWARDED_ALLOW_IPS`). Não exponha a porta do contêiner diretamente na internet.

Gere a chave do autenticador em um terminal confiável com `python -c "import pyotp; print(pyotp.random_base32())"` após instalar as dependências. Cadastre a chave manualmente no aplicativo autenticador. Preencha os segredos somente no ambiente do serviço.

[Documentação do serviço App no EasyPanel](https://easypanel.io/docs/services/app)

### Testar o painel

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
```

Os testes usam um banco temporário e simulam uma compra via Pix sem movimentar dinheiro. Eles verificam o cadastro e a aprovação de motoristas, a migração do banco, as permissões, a confirmação sem crédito duplicado e a reserva concorrente do último crédito.

## Configurar o WhatsApp

Em `config.js`, preencha `whatsappNumber` com o número oficial do WhatsApp Business em formato internacional, usando somente os dígitos de 55, DDD e número. Com o campo vazio, o aplicativo oferece a revisão e a cópia da mensagem em modo de teste.

Com o número configurado, o aplicativo usa `wa.me` para abrir a conversa com o pedido preenchido. O passageiro confere e envia a mensagem. A equipe responde com preço e disponibilidade, confirma a corrida na conversa e registra cada trecho no painel quando for atribuir o motorista. Os horários do formulário seguem o fuso do dispositivo do passageiro.

O padrão de abertura de conversa com texto preenchido teve como referência a implementação do Eclipse Club.

## Instalação e conexão

Na hospedagem HTTPS, use a opção de instalar ou adicionar à tela de início do navegador. Após a primeira visita com internet, a tela pode abrir sem conexão e permite preparar e copiar o texto. Para abrir o Maps ou o WhatsApp é preciso reconectar.

## Localização e Google Maps

O passageiro pode tocar em **Usar minha localização** para preencher a saída com as coordenadas do aparelho. A localização requer HTTPS e a permissão do navegador. A saída também pode ser preenchida manualmente.

Em **Buscar destino no Google Maps**, o passageiro pode pesquisar o nome digitado, conferir o local e colar o endereço no destino. O aplicativo inclui Miranda (MS) nas buscas por nome e preserva os pontos fornecidos em coordenadas.

Na revisão, o passageiro pode conferir a ida e a volta no Google Maps. Os links seguem junto com o pedido do WhatsApp. A rota de moto usa o modo de duas rodas onde o Google Maps oferece cobertura. A integração usa [links do Google Maps](https://developers.google.com/maps/documentation/urls/get-started) e dispensa chaves de API.

## Capturas

[Formulário no celular](docs/pedido-no-celular.webp) · [Revisão de ida e volta](docs/revisao-no-celular.webp)

## Teste manual

1. Peça uma corrida de carro na hora e confira o trajeto na revisão.
2. Agende uma ida de moto e uma volta de carro. Confira os horários e a inversão do trajeto.
3. Tente escolher uma volta anterior à ida. O formulário deve pedir outro horário.
4. Copie a mensagem. Se o número oficial estiver configurado, confira se o botão abre a conversa correta no WhatsApp.
