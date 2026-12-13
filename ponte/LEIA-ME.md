# Ponte Arbel3D (programa do PC)

Liga o app **Arbel3D Produção** às impressoras. Quando você toca em **Imprimir agora** no app,
este programa monta a mesa, fatia no **Anycubic Slicer Next** e manda imprimir na **Kobra X**.
O PC precisa ficar ligado, na mesma rede das impressoras, com esta janela aberta.

```
App (celular/PC) → nuvem (Firebase) → Ponte no PC → Anycubic Slicer Next → Kobra X
```

## Instalação (uma vez)

1. Tenha o **Anycubic Slicer Next** instalado e abra ele pelo menos uma vez com a Kobra X configurada.
2. Descompacte esta pasta `ponte` em um lugar fixo, por exemplo `C:\Arbel3D\ponte`.
3. Dê dois cliques em **instalar.bat**. Ele instala o Python 3.13 se precisar, as bibliotecas
   e o módulo da Kobra X, e cria a pasta `modelos` e o arquivo `config.json`.
4. **Chave do Firebase** (deixa a ponte ler e gravar os pedidos):
   console.firebase.google.com → projeto **arbel3d** → engrenagem **Configurações do projeto** →
   aba **Contas de serviço** → **Gerar nova chave privada**. Salve o arquivo nesta pasta com o nome
   `arbel3d-chave.json`. **Não compartilhe esse arquivo com ninguém e não suba no GitHub.**
5. Edite o **config.json** (Bloco de Notas):
   - `fatiadores`: caminho do Anycubic Slicer Next (o padrão já é o da instalação normal).
   - Em `impressoras`, o nome tem que ser **igual ao apelido no app** (ex.: `Kobra X`).
   - `ip` da impressora:
     - **Kobra X**: ative o **Modo LAN** (Configurações → Rede → Modo LAN) e anote o "WiFi IP".
       No Modo LAN ela sai da nuvem da Anycubic enquanto o modo estiver ligado.
   - Perfis: deixando vazio, a ponte usa os perfis de fábrica
     (`Anycubic Kobra X 0.4 nozzle`, `0.20mm Standard @Anycubic Kobra X`, `Anycubic PLA @Anycubic Kobra X 0.4 nozzle`).
     Para usar os **seus perfis salvos** no fatiador, escreva o nome exatamente como aparece nele.
6. Coloque o **STL de cada peça** na pasta `modelos`, com o **mesmo nome da peça no catálogo do app**
   (ex.: peça "Terminal" → `modelos\Terminal.stl`).
7. Dê dois cliques em **testar.bat**. Tudo tem que aparecer **OK**.

## Uso no dia a dia

- Dê dois cliques em **iniciar.bat** e deixe a janela aberta. (Para abrir sozinho com o Windows:
  `Win + R` → `shell:startup` → coloque ali um atalho do `iniciar.bat`.)
- No app, aba **Imprimir**: escolha impressora, peça e quantidade, e toque em **Imprimir agora**.
  O app mostra o andamento: *pendente → fatiando → enviando → imprimindo* (ou o erro).
- **Sempre confira se a mesa da impressora está vazia e limpa antes de mandar.** A impressão começa sozinha.

## Otimizar custo

No app (aba **Imprimir** ou botão **Otimizar** no Catálogo), toque em **Otimizar custo**. A ponte fatia a peça em
várias versões — camada 0,24 e 0,28 mm, preenchimento 10% e 5%, 2 paredes e as combinações "Equilibrado" e
"Econômico" — e o app mostra o custo por peça de cada uma e quanto economiza. Nada é impresso.
Escolhendo **Usar**, a peça passa a ser impressa com esses ajustes. Imprima uma de teste antes: versões mais
baratas costumam ser menos resistentes ou ter acabamento mais áspero.

## Primeiro teste com segurança

O `config.json` já vem com `"so_fatiar": true`. Assim a ponte só fatia e salva o arquivo na pasta
`fatiados`, sem enviar para a impressora. Abra esse arquivo no fatiador para conferir a mesa. Quando estiver
tudo certo, mude para `false` e reinicie a ponte.

## Problemas comuns

| Mensagem | O que fazer |
|---|---|
| Não achei o arquivo 'X.stl' | Coloque o STL em `modelos` com o nome igual ao do catálogo. |
| A impressora 'X' não está no config.json | O apelido no app e no `config.json` precisam ser iguais. |
| Perfil '…' não encontrado | Confira o nome do perfil (a mensagem mostra os parecidos) ou deixe vazio para o de fábrica. |
| Kobra X: … (recusa) | Ela precisa estar no Modo LAN e parada. Veja a tela da impressora. |
| O fatiador não gerou o G-code | Veja o `ponte.log`; teste abrindo o STL no fatiador com o mesmo perfil. |

O histórico fica em `ponte.log`.

Créditos: o envio para a Kobra X usa o projeto aberto
[kobra-x-mcp](https://github.com/fralapo/kobra-x-mcp) (licença MIT). A leitura dos perfis segue o projeto aberto
[anycubic-slicer-mcp](https://github.com/EmreTekir/anycubic-slicer-mcp) (licença MIT).
