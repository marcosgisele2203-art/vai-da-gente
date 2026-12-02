# Motoristas, corridas e créditos

O passageiro de Miranda (MS) pede pelo formulário e envia a mensagem ao atendimento no WhatsApp. O motorista pode se cadastrar pelo aplicativo e consultar a situação do pedido. O administrador analisa os cadastros e registra cada trecho que combinou com o passageiro. Depois da aprovação, o motorista entra no painel para ver os trechos atribuídos, o saldo e a loja.

A loja usa pacotes cadastrados pelo administrador, com preço em centavos e quantidade de créditos. O motorista abre o pedido de compra e recebe as instruções Pix. A confirmação é manual, depois da conferência do extrato, com uma referência bancária única. O preço combinado fica registrado mesmo que um novo pacote seja cadastrado.

Cada trecho atribuído reserva um crédito. Concluir converte a reserva em um débito. Cancelar libera a reserva. Ida e volta são duas viagens. No painel, as situações aberta, concluída e cancelada aparecem ao lado de cada trajeto.

O aplicativo usa FastAPI e SQLite, com uma instância e um volume persistente. O motorista vê apenas as próprias compras, corridas e movimentações. A equipe verifica as regras do piloto antes de usar dinheiro real.
