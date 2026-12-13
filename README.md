# Arbel3D Produção

App de gestão da produção de impressão 3D da Arbel3D: funciona no PC e no celular e pode ser instalado como aplicativo.

## O que faz
- **Calculadora**: importa `.gcode` / `.gcode.3mf` (Anycubic SlicerNext, Creality Print, OrcaSlicer, Bambu Studio), calcula custo (material, energia, desgaste, embalagem, mão de obra, reserva de falhas) e preço por canal de venda.
- **Produção**: fila por impressora, tempo restante, concluir / falhou / cancelar e devolver filamento.
- **Filamentos**: estoque de rolos, pesagem na balança (desconta a tara), alerta de rolo acabando, previsão de consumo.
- **Imprimir na farm**: escolhe impressora e peça, monta a mesa sozinho (quantidade, *mesa cheia*, limite, espaço entre peças, suporte), mostra a prévia e envia para a produção. Com o STL da peça, baixa a mesa pronta em `.3mf` para abrir no fatiador.
- **Otimizar custo**: o programa do PC fatia a peça em várias versões e o app mostra a mais barata.
- **Pedidos**, **Catálogo** com estoque, **Painel** do mês e **manutenção** por horas impressas.

## Programa do PC (imprimir direto)
A pasta [`ponte/`](ponte/) tem a **Ponte Arbel3D**: roda no PC, recebe as mesas do botão *Imprimir agora*, fatia no Anycubic Slicer Next e manda para a Kobra X; também otimiza o custo de cada peça. Veja o [LEIA-ME](ponte/LEIA-ME.md).

## Como instalar
- **PC (Chrome/Edge)**: abra o link do site e clique no ícone de instalar na barra de endereço.
- **Android (Chrome)**: menu ⋮ → *Instalar app* / *Adicionar à tela inicial*.
- **iPhone (Safari)**: Compartilhar → *Adicionar à Tela de Início*.

## Dados e sincronização (Firebase)
Sem nuvem, os dados ficam no aparelho (dá para levar com **Ajustes → Baixar backup**).
Para PC e celular ficarem sempre iguais, ligue o Firebase (grátis no plano Spark):

1. Em https://console.firebase.google.com crie um projeto (ex.: `arbel3d`).
2. **Build → Firestore Database → Create database** (modo produção, região `southamerica-east1`).
3. Na aba **Rules** do Firestore, cole o conteúdo de [`firestore.rules`](firestore.rules) e publique.
4. **Build → Authentication → Get started → Google** → ativar.
5. Em **Authentication → Settings → Authorized domains**, adicione `arthurarruda187-create.github.io`.
6. **Configurações do projeto → Seus apps → Web (</>)**, registre o app e copie o `firebaseConfig`.
7. Cole o `firebaseConfig` em [`config.js`](config.js) (ou no app, em **Ajustes → Nuvem**).
8. No app: **Ajustes → Entrar com Google**. No aparelho onde já havia dados, toque em **Enviar dados deste aparelho** uma vez.

## Publicar no GitHub Pages
Settings → Pages → Source: *Deploy from a branch* → `main` / `(root)`.
