# Vai da Gente

Aplicativo web para solicitar corridas de carro ou moto em Miranda (MS). O passageiro informa origem, destino e um ponto de referência opcional. Pode pedir uma corrida na hora ou agendar a ida e a volta com veículos diferentes. A volta usa o trajeto inverso da ida.

## Executar

Na pasta do projeto, rode:

```sh
python3 -m http.server 3000
```

Abra http://localhost:3000 no navegador. O projeto também roda em hospedagem estática.

## Publicar no EasyPanel

1. No projeto do EasyPanel, crie um serviço do tipo **App** chamado `vai-da-gente`.
2. Em **Source → GitHub**, use o repositório `marcosgisele2203-art/vai-da-gente`, a branch `main` e o **Build Path** `/`. Para acessar o repositório privado, configure no EasyPanel o token do GitHub com acesso ao repositório.
3. Em **Build**, selecione **Dockerfile** e use o caminho `Dockerfile` na raiz.
4. Em **Domains**, selecione o domínio do serviço, use o caminho `/`, o protocolo interno **HTTP** e a porta de destino **80**. Ative HTTPS no domínio público para permitir a instalação do aplicativo pelo navegador.
5. Clique em **Deploy**. Abra o domínio e revise uma corrida para conferir o botão **Abrir no WhatsApp**.

A imagem serve os arquivos pelo Nginx. O número do WhatsApp é lido de `config.js`. Para alterá-lo, atualize o arquivo no GitHub e faça um novo deploy. O serviço dispensa banco de dados, volumes e variáveis de ambiente.

[Documentação do serviço App no EasyPanel](https://easypanel.io/docs/services/app)

## Configurar o WhatsApp

Em `config.js`, preencha `whatsappNumber` com o número oficial do WhatsApp Business em formato internacional, usando somente os dígitos de 55, DDD e número. Com o campo vazio, o aplicativo oferece a revisão e a cópia da mensagem em modo de teste.

Com o número configurado, o aplicativo usa `wa.me` para abrir a conversa com o pedido preenchido. O passageiro confere e envia a mensagem. A equipe responde com preço e disponibilidade e confirma a corrida na conversa. A primeira versão não armazena pedidos e não faz despacho ou cobrança automática. Os horários seguem o fuso do dispositivo do passageiro.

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
