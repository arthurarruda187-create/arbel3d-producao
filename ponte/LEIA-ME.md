# Ponte Arbel3D (programa do PC)

Liga o app **Arbel3D Produção** às impressoras. Quando você toca em **Imprimir agora** no app,
este programa monta a mesa, fatia no **Anycubic Slicer Next** (ou no OrcaSlicer) e manda imprimir na **K1** ou na **Kobra X**.
O PC precisa ficar ligado, na mesma rede das impressoras, com esta janela aberta.

```
App (celular/PC) → nuvem (Firebase) → Ponte no PC → Anycubic Slicer Next / OrcaSlicer → K1 / Kobra X
```

## Instalação (uma vez)

1. Fatiadores:
   - **Kobra X**: usa o **Anycubic Slicer Next** que você já tem. Abra ele pelo menos uma vez com a Kobra X configurada.
   - **K1**: o Anycubic Slicer Next só traz perfis da Anycubic. Por isso a K1 usa o **OrcaSlicer**
     (grátis, `orcaslicer.com`), que já vem com o perfil da K1. Se preferir fatiar a K1 também no Slicer Next,
     crie nele um perfil de impressora da K1 e troque `"fatiador": "orca"` por `"anycubic"` na K1, com os nomes dos perfis.
2. Descompacte esta pasta `ponte` em um lugar fixo, por exemplo `C:\Arbel3D\ponte`.
3. Dê dois cliques em **instalar.bat**. Ele instala o Python 3.13 se precisar, as bibliotecas
   e o módulo da Kobra X, e cria a pasta `modelos` e o arquivo `config.json`.
4. **Chave do Firebase** (deixa a ponte ler e gravar os pedidos):
   console.firebase.google.com → projeto **arbel3d** → engrenagem **Configurações do projeto** →
   aba **Contas de serviço** → **Gerar nova chave privada**. Salve o arquivo nesta pasta com o nome
   `arbel3d-chave.json`. **Não compartilhe esse arquivo com ninguém e não suba no GitHub.**
5. Edite o **config.json** (Bloco de Notas):
   - `fatiadores`: caminho de cada fatiador (o padrão já é o da instalação normal).
   - Em `impressoras`, o nome tem que ser **igual ao apelido no app** (ex.: `K1`, `Kobra X`).
   - `ip` de cada impressora:
     - **K1**: tela → Configurações → Rede → IP.
     - **Kobra X**: ative o **Modo LAN** (Configurações → Rede → Modo LAN) e anote o "WiFi IP".
       No Modo LAN ela sai da nuvem da Anycubic enquanto o modo estiver ligado.
   - Perfis: deixando vazio, a ponte usa os perfis de fábrica
     (Kobra X: `Anycubic Kobra X 0.4 nozzle`, `0.20mm Standard @Anycubic Kobra X`, `Anycubic PLA @Anycubic Kobra X 0.4 nozzle`;
     K1: `Creality K1 (0.4 nozzle)`, `0.20mm Standard @Creality K1 (0.4 nozzle)`, `Generic PLA @Creality K1-all`).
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
[kobra-x-mcp](https://github.com/fralapo/kobra-x-mcp) (licença MIT). O envio para a K1 segue o mesmo método
do OrcaSlicer (tipo de host CrealityPrint). A leitura dos perfis segue o projeto aberto
[anycubic-slicer-mcp](https://github.com/EmreTekir/anycubic-slicer-mcp) (licença MIT).
