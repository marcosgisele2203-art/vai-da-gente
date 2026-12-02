# Vai da Gente

Aplicativo web para solicitar corridas de carro ou moto em uma cidade pequena. O passageiro informa origem, destino e um ponto de referência opcional. Pode pedir uma corrida na hora ou agendar a ida e a volta com veículos diferentes. A volta usa o trajeto inverso da ida.

## Executar

Na pasta do projeto, rode:

```sh
python3 -m http.server 3000
```

Abra http://localhost:3000 no navegador. O projeto também roda em hospedagem estática.

## Configurar o WhatsApp

Em `config.js`, preencha `whatsappNumber` com o número oficial do WhatsApp Business em formato internacional, usando somente os dígitos de 55, DDD e número. Com o campo vazio, o aplicativo oferece a revisão e a cópia da mensagem em modo de teste.

Com o número configurado, o aplicativo usa `wa.me` para abrir a conversa com o pedido preenchido. O passageiro confere e envia a mensagem. A equipe responde com preço e disponibilidade e confirma a corrida na conversa. A primeira versão não armazena pedidos e não faz despacho ou cobrança automática. Os horários seguem o fuso do dispositivo do passageiro.

O padrão de abertura de conversa com texto preenchido teve como referência a implementação do Eclipse Club.

## Instalação e conexão

Na hospedagem HTTPS, use a opção de instalar ou adicionar à tela de início do navegador. Após a primeira visita com internet, a tela pode abrir sem conexão e permite preparar e copiar o texto. Para abrir o atendimento no WhatsApp é preciso reconectar. O aplicativo não solicita localização, câmera ou acesso aos contatos.

## Capturas

[Formulário no celular](docs/pedido-no-celular.webp) · [Revisão de ida e volta](docs/revisao-no-celular.webp)

## Teste manual

1. Peça uma corrida de carro na hora e confira o trajeto na revisão.
2. Agende uma ida de moto e uma volta de carro. Confira os horários e a inversão do trajeto.
3. Tente escolher uma volta anterior à ida. O formulário deve pedir outro horário.
4. Copie a mensagem. Se o número oficial estiver configurado, confira se o botão abre a conversa correta no WhatsApp.
