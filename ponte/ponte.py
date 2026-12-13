"""Ponte Arbel3D: recebe as mesas enviadas pelo app, fatia (Anycubic Slicer Next ou OrcaSlicer) e manda imprimir.

Fluxo de cada pedido (users/<uid>/farmq/<id> no Firestore, criado pelo botão "Imprimir agora"):
  pendente -> fatiando -> enviando -> imprimindo   (ou "erro", com a mensagem)

- A mesa é montada aqui, a partir do STL em modelos/<nome da peça>.stl, com a mesma regra do app
  (grade centralizada, gira 90° se couber mais, espaço entre peças escolhido no app).
- O fatiamento usa a linha de comando do Anycubic Slicer Next ou do OrcaSlicer (--arrange 0 mantém as posições).
- Creality K1: envio HTTP em http://<ip>/upload/<arquivo> e início pelo WebSocket da porta 9999,
  como o próprio OrcaSlicer faz com o tipo de host "CrealityPrint".
- Anycubic Kobra X: modo LAN, usando o projeto aberto kobra-x-mcp (envio + início).

Uso:  python ponte.py            (fica rodando)
      python ponte.py --testar   (confere configuração, OrcaSlicer, perfis e impressoras)
"""
from __future__ import annotations

import asyncio
import json
import os
import queue
import re
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import zipfile
from pathlib import Path

VERSAO = "1.2"
BASE = Path(__file__).resolve().parent
try:
    sys.stdout.reconfigure(encoding="utf-8")  # acentos no console do Windows
except Exception:
    pass


def log(msg: str) -> None:
    linha = time.strftime("%d/%m %H:%M:%S ") + msg
    print(linha, flush=True)
    try:
        with open(BASE / "ponte.log", "a", encoding="utf-8") as f:
            f.write(linha + "\n")
    except OSError:
        pass


def carregar_config() -> dict:
    p = BASE / "config.json"
    if not p.exists():
        sys.exit("Falta o arquivo config.json. Copie config.exemplo.json para config.json e preencha.")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


CFG = carregar_config()

# ---------------------------------------------------------------- fatiadores e perfis
# Os dois são da mesma família (Bambu Studio -> OrcaSlicer -> Anycubic Slicer Next) e têm a mesma
# linha de comando. Os perfis são "achatados" aqui (herança resolvida), como a linha de comando espera.
FATIADORES = {
    "anycubic": {"exe": r"C:\Program Files\AnycubicSlicerNext\AnycubicSlicerNext.exe", "dados": "AnycubicSlicerNext",
                 "conf": "AnycubicSlicerNext.conf"},
    "orca": {"exe": r"C:\Program Files\OrcaSlicer\orca-slicer.exe", "dados": "OrcaSlicer", "conf": "OrcaSlicer.conf"},
}
PERFIS_PADRAO = {
    "k1": ("Creality K1 (0.4 nozzle)", "0.20mm Standard @Creality K1 (0.4 nozzle)", "Generic PLA @Creality K1-all"),
    "kobrax": ("Anycubic Kobra X 0.4 nozzle", "0.20mm Standard @Anycubic Kobra X",
               "Anycubic PLA @Anycubic Kobra X 0.4 nozzle"),
}
FATIADOR_PADRAO = {"kobrax": "anycubic", "k1": "orca"}
TIPOS = ("machine", "process", "filament")


def fatiador_da(imp: dict) -> tuple[str, Path]:
    qual = imp.get("fatiador") or FATIADOR_PADRAO.get(imp.get("tipo", ""), "anycubic")
    if qual not in FATIADORES:
        raise RuntimeError(f"Fatiador '{qual}' desconhecido: use 'anycubic' ou 'orca'.")
    exe = Path((CFG.get("fatiadores") or {}).get(qual) or FATIADORES[qual]["exe"])
    return qual, exe


class Perfis:
    """Perfis de sistema e do usuário de um fatiador, com a herança ("inherits") resolvida."""

    def __init__(self, qual: str, exe: Path):
        info = FATIADORES[qual]
        dados = Path(os.environ.get("APPDATA", str(Path.home() / ".config"))) / info["dados"]
        pasta_usuario = "default"
        try:
            texto = (dados / info["conf"]).read_text(encoding="utf-8-sig", errors="replace")
            texto = re.sub(r"\n#[^\n]*\s*$", "", texto.rstrip())
            pasta_usuario = (json.loads(texto).get("app") or {}).get("preset_folder") or "default"
        except (OSError, ValueError, AttributeError):
            pass
        self.tab = {k: {} for k in TIPOS}
        self.apelidos: dict = {}
        self.escondidos = {k: {} for k in TIPOS}
        sistema = dados / "system"
        if not sistema.is_dir():
            sistema = exe.parent / "resources" / "profiles"
        for fab in (sorted(p for p in sistema.iterdir() if p.is_dir()) if sistema.is_dir() else []):
            for k in TIPOS:
                self._ler(k, fab / k, "system")
        for k in TIPOS:
            antes = dict(self.tab[k])
            self._ler(k, dados / "user" / pasta_usuario / k, "user")
            self.escondidos[k] = {n: p for n, p in antes.items() if self.tab[k][n] is not p}

    def _ler(self, k: str, pasta: Path, origem: str) -> None:
        if not pasta.is_dir():
            return
        for arq in sorted(pasta.rglob("*.json")):
            try:
                raw = json.loads(arq.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            if isinstance(raw, dict) and raw.get("type") != "machine_model":
                nome = raw.get("name") or arq.stem
                item = {"nome": nome, "origem": origem, "raw": raw}
                self.tab[k][nome] = item
                self.apelidos.setdefault(k, {})[arq.stem] = item  # o nome do arquivo também vale

    def _pai(self, k, p):
        pai = p["raw"].get("inherits") or ""
        if not pai:
            return None
        if pai == p["nome"]:
            return self.escondidos[k].get(pai)
        return self.tab[k].get(pai) or self.apelidos.get(k, {}).get(pai)

    def achar(self, k: str, nome: str) -> dict:
        if nome in self.tab[k]:
            return self.tab[k][nome]
        if nome in self.apelidos.get(k, {}):
            return self.apelidos[k][nome]
        achados = [p for n, p in self.tab[k].items() if nome.lower() in n.lower()
                   and str(p["raw"].get("instantiation", "true")).lower() == "true"]
        exatos = [p for p in achados if p["nome"].lower() == nome.lower()]
        if exatos or len(achados) == 1:
            return (exatos or achados)[0]
        dica = ", ".join(sorted(p["nome"] for p in achados)[:8])
        raise RuntimeError(f"Perfil '{nome}' não encontrado" + (f" (parecidos: {dica})" if dica else "") + ".")

    def achatar(self, k: str, nome: str) -> dict:
        cadeia, p = [], self.achar(k, nome)
        while p is not None and len(cadeia) < 30:
            cadeia.append(p)
            pai = p["raw"].get("inherits") or ""
            p = self._pai(k, p)
            if pai and p is None:
                raise RuntimeError(f"O perfil '{cadeia[-1]['nome']}' herda de '{pai}', que não foi encontrado.")
        cfg: dict = {}
        for item in reversed(cadeia):
            cfg.update(item["raw"])
        cfg.update({"name": cadeia[0]["nome"], "type": k, "inherits": "",
                    "from": "system" if cadeia[0]["origem"] == "system" else "User"})
        return cfg

    def raiz_sistema(self, k: str, nome: str) -> str:
        p = self.achar(k, nome)
        for _ in range(30):
            if p is None:
                break
            if p["origem"] == "system" and str(p["raw"].get("instantiation", "true")).lower() == "true":
                return p["nome"]
            p = self._pai(k, p)
        return nome


_perfis_cache: dict = {}


def escrever_perfis(imp: dict, pasta: Path, ajustes: dict | None = None) -> tuple[Path, list[str], str]:
    qual, exe = fatiador_da(imp)
    if not exe.exists():
        raise RuntimeError(f"Não achei o fatiador ({qual}) em {exe}. Ajuste em config.json > fatiadores.")
    if qual not in _perfis_cache:
        _perfis_cache[qual] = Perfis(qual, exe)
    st = _perfis_cache[qual]
    pad = PERFIS_PADRAO.get(imp.get("tipo", ""), ("", "", ""))
    nm, npr, nf = imp.get("perfil_maquina") or pad[0], imp.get("perfil_processo") or pad[1], imp.get("perfil_filamento") or pad[2]
    maq, proc, fil = st.achatar("machine", nm), st.achatar("process", npr), st.achatar("filament", nf)
    raiz = st.raiz_sistema("machine", nm)
    if maq["name"] != raiz:
        maq["inherits"] = raiz  # a linha de comando confere compatibilidade pelo perfil de sistema
    compat = sorted({raiz, maq["name"]})
    proc.update({"compatible_printers": compat, "compatible_printers_condition": ""})
    fil.update({"compatible_printers": compat, "compatible_printers_condition": "",
                "compatible_prints": [], "compatible_prints_condition": ""})
    for chave, valor in (ajustes or {}).items():
        if chave in AJUSTES_PERMITIDOS:
            proc[chave] = str(valor)
    for nome, cfg in (("machine.json", maq), ("process.json", proc), ("filament.json", fil)):
        (pasta / nome).write_text(json.dumps(cfg, indent=1, ensure_ascii=False), encoding="utf-8")
    args = ["--load-settings", "machine.json;process.json", "--load-filaments", "filament.json"]
    escrever_perfis.ultimo_processo = proc
    return exe, args, f"{qual}: {maq['name']} | {proc['name']} | {fil['name']}"


# ---------------------------------------------------------------- STL e mesa
def ler_stl(caminho: Path):
    dados = caminho.read_bytes()
    pts = []
    if len(dados) >= 84:
        n = struct.unpack_from("<I", dados, 80)[0]
        if 84 + n * 50 == len(dados):
            for i in range(n):
                o = 84 + i * 50 + 12
                for k in range(3):
                    pts.append(struct.unpack_from("<3f", dados, o + k * 12))
    if not pts:
        texto = dados.decode("utf-8", "ignore")
        for m in re.finditer(r"vertex\s+(\S+)\s+(\S+)\s+(\S+)", texto):
            pts.append((float(m[1]), float(m[2]), float(m[3])))
    if len(pts) < 3:
        raise RuntimeError(f"Não consegui ler o STL {caminho.name}.")
    mn = [min(p[k] for p in pts) for k in range(3)]
    mx = [max(p[k] for p in pts) for k in range(3)]
    cx, cy = (mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2
    idx: dict = {}
    verts: list = []
    tris: list = []

    def vid(p):
        chave = (round(p[0] - cx, 4), round(p[1] - cy, 4), round(p[2] - mn[2], 4))
        i = idx.get(chave)
        if i is None:
            i = idx[chave] = len(verts)
            verts.append(chave)
        return i

    for i in range(0, len(pts) - 2, 3):
        a, b, c = vid(pts[i]), vid(pts[i + 1]), vid(pts[i + 2])
        if a != b and b != c and a != c:
            tris.append((a, b, c))
    return verts, tris, mx[0] - mn[0], mx[1] - mn[1]


def montar_grade(bx, by, w, d, gap, qtd):
    def caber(W, D):
        c = max(0, int((bx + gap) // (W + gap)))
        r = max(0, int((by + gap) // (D + gap)))
        return c, r, W, D
    a, b = caber(w, d), caber(d, w)
    girar = b[0] * b[1] > a[0] * a[1]
    c, r, W, D = b if girar else a
    n = min(qtd, c * r)
    if n <= 0:
        return [], girar, 0
    cols = min(c, n)
    rows = -(-n // cols)
    tw, td = cols * W + (cols - 1) * gap, rows * D + (rows - 1) * gap
    x0, y0 = (bx - tw) / 2, (by - td) / 2
    centros = [(x0 + (i % cols) * (W + gap) + W / 2, y0 + (i // cols) * (D + gap) + D / 2) for i in range(n)]
    return centros, girar, c * r


def escrever_3mf(destino: Path, nome: str, verts, tris, centros, girar):
    v = "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in verts)
    t = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris)
    rot = "0 1 0 -1 0 0 0 0 1" if girar else "1 0 0 0 1 0 0 0 1"
    nome_xml = re.sub(r'[<>&"]', "", nome)
    objs = "".join(f'<object id="{i+1}" name="{nome_xml} {i+1}" type="model"><mesh><vertices>{v}</vertices>'
                   f'<triangles>{t}</triangles></mesh></object>' for i in range(len(centros)))
    itens = "".join(f'<item objectid="{i+1}" transform="{rot} {x:.3f} {y:.3f} 0"/>' for i, (x, y) in enumerate(centros))
    modelo = ('<?xml version="1.0" encoding="UTF-8"?><model unit="millimeter" xml:lang="pt-BR" '
              'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
              f'<resources>{objs}</resources><build>{itens}</build></model>')
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel0" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/3dmodel.model", modelo)


def achar_modelo(nome_peca: str) -> Path:
    pasta = BASE / CFG.get("pasta_modelos", "modelos")
    alvo = nome_peca.strip().lower()
    for arq in pasta.glob("*.stl"):
        if arq.stem.strip().lower() == alvo:
            return arq
    raise RuntimeError(f"Não achei o arquivo '{nome_peca}.stl' na pasta {pasta}. Coloque o STL da peça lá com esse nome.")


# ---------------------------------------------------------------- fatiamento
SUPORTE = {
    "arquivo": {},
    "nenhum": {"enable_support": "0"},
    "criticas": {"enable_support": "1", "support_critical_regions_only": "1", "support_on_build_plate_only": "0"},
    "mesa": {"enable_support": "1", "support_critical_regions_only": "0", "support_on_build_plate_only": "1"},
    "tudo": {"enable_support": "1", "support_critical_regions_only": "0", "support_on_build_plate_only": "0"},
}
AJUSTES_PERMITIDOS = {"layer_height", "sparse_infill_density", "wall_loops", "top_shell_layers", "bottom_shell_layers",
                      "enable_support", "support_critical_regions_only", "support_on_build_plate_only"}


def ler_estimativa(texto: str) -> tuple[float, float]:
    m = re.search(r"total estimated time\s*[:=]\s*([^\n;]+)", texto, re.I) or \
        re.search(r"estimated printing time[^=:\n]*[:=]\s*([^\n;]+)", texto, re.I)
    minutos = 0.0
    if m:
        for qtd, un in re.findall(r"(\d+)\s*([dhms])", m[1]):
            minutos += int(qtd) * {"d": 1440, "h": 60, "m": 1, "s": 1 / 60}[un]
    g = re.search(r"total filament weight \[g\]\s*[:=]\s*([\d.]+)", texto, re.I) or \
        re.search(r"filament used \[g\]\s*[:=]\s*([\d.]+)", texto, re.I)
    return minutos, float(g[1]) if g else 0.0


def fatiar(imp: dict, plate: Path, pasta: Path, suporte: str, ajustes: dict | None = None) -> tuple[Path, float, float]:
    exe, args_perfis, desc = escrever_perfis(imp, pasta, {**(ajustes or {}), **SUPORTE.get(suporte, {})})
    log("Perfis: " + desc)
    saida = pasta / "saida"
    saida.mkdir(exist_ok=True)
    cmd = [str(exe), "--slice", "0", "--outputdir", "saida", *args_perfis, "--export-3mf", "mesa.gcode.3mf",
           "--arrange", "0", "--orient", "0", plate.name]
    log("Fatiando…")
    r = subprocess.run(cmd, cwd=pasta, capture_output=True, text=True, encoding="utf-8", errors="ignore",
                       timeout=int(CFG.get("tempo_max_fatiar_s", 1800)))
    gcodes = sorted(saida.glob("plate_*.gcode"))
    arq3mf = saida / "mesa.gcode.3mf"
    gcode = pasta / "mesa.gcode"
    seg = gramas = 0.0
    if gcodes:
        gcode.write_bytes(gcodes[0].read_bytes())
    elif arq3mf.exists():
        with zipfile.ZipFile(arq3mf) as z:
            nomes = [n for n in z.namelist() if re.fullmatch(r"Metadata/plate_\d+\.gcode", n)]
            if nomes:
                gcode.write_bytes(z.read(nomes[0]))
    if not gcode.exists():
        resultado = (saida / "result.json").read_text(encoding="utf-8", errors="ignore")[:400] if (saida / "result.json").exists() else ""
        log("Saída do fatiador:\n" + (r.stdout[-1500:] + r.stderr[-1500:]))
        raise RuntimeError(f"O fatiador não gerou o G-code (código {r.returncode}). {resultado}".strip())
    if arq3mf.exists():
        with zipfile.ZipFile(arq3mf) as z:
            if "Metadata/slice_info.config" in z.namelist():
                info = z.read("Metadata/slice_info.config").decode("utf-8", "ignore")
                m = re.search(r'key="prediction"\s+value="([\d.]+)"', info)
                seg = float(m[1]) if m else 0.0
                gramas = sum(float(x) for x in re.findall(r'key="weight"\s+value="([\d.]+)"', info))
    if not seg or not gramas:
        with open(gcode, "rb") as f:
            cab = f.read(400000).decode("utf-8", "ignore")
            f.seek(max(0, gcode.stat().st_size - 400000))
            cab += f.read().decode("utf-8", "ignore")
        mins, g = ler_estimativa(cab)
        seg, gramas = seg or mins * 60, gramas or g
    return gcode, seg / 60, gramas


# ---------------------------------------------------------------- envio: Creality K1
def enviar_k1(imp: dict, gcode: Path, nome: str) -> None:
    import requests
    import websocket  # websocket-client
    ip = imp["ip"]
    with open(gcode, "rb") as f:
        r = requests.post(f"http://{ip}/upload/{requests.utils.quote(nome)}",
                          files={"file": (nome, f, "application/octet-stream")}, timeout=600)
    if r.status_code >= 300:
        raise RuntimeError(f"A K1 recusou o arquivo (HTTP {r.status_code}).")
    log(f"K1: arquivo {nome} enviado.")
    caminho = f"/usr/data/printer_data/gcodes/{nome}"
    ws = websocket.create_connection(f"ws://{ip}:9999", timeout=10)
    try:
        ws.send(json.dumps({"method": "set", "params": {"opGcodeFile": "printprt:" + caminho}}))
        try:
            ws.recv()  # a K1 costuma fechar a conexão logo depois de aceitar: erro aqui é normal
        except Exception:
            pass
    finally:
        try:
            ws.close()
        except Exception:
            pass
    log("K1: comando de impressão enviado.")


def testar_k1(imp: dict) -> str:
    import requests
    r = requests.get(f"http://{imp['ip']}/info", timeout=5)
    return f"respondeu (HTTP {r.status_code})"


# ---------------------------------------------------------------- envio: Anycubic Kobra X
_kobra = None


def modulo_kobra(ip: str):
    global _kobra
    if _kobra is None:
        os.environ["KOBRA_HOST"] = ip
        pasta = BASE / "kobra-x-mcp"
        if not (pasta / "server.py").exists():
            raise RuntimeError("Falta a pasta kobra-x-mcp (rode o instalar.bat de novo).")
        sys.path.insert(0, str(pasta))
        import server as kobra  # noqa: E402
        _kobra = kobra
    return _kobra


OK_KOBRA = {"accepted", "started", "received", "verified"}


def enviar_kobra(imp: dict, gcode: Path, nome: str) -> None:
    k = modulo_kobra(imp["ip"])
    caminho = str(gcode.resolve())

    async def rodar():
        k.PRINTER = k.Printer(imp["ip"])  # um por execução: travas e conexões ficam no laço atual
        try:
            build_up = lambda: k._build_upload(caminho, nome)  # noqa: E731
            plano = await build_up()
            res = await k.PRINTER.perform(plano, build_up)
            if res.get("outcome") not in OK_KOBRA:
                raise RuntimeError(f"A Kobra X não aceitou o arquivo: {res.get('outcome')} {res.get('detail') or res.get('message') or ''}")
            log(f"Kobra X: arquivo {nome} enviado.")
            build_st = lambda: k._build_start(nome, bool(imp.get("nivelar_mesa", True)))  # noqa: E731
            plano = await build_st()
            res = await k.PRINTER.perform(plano, build_st)
            if res.get("outcome") not in OK_KOBRA:
                raise RuntimeError(f"A Kobra X não começou: {res.get('outcome')} {res.get('detail') or ''}. Confira no painel.")
            log("Kobra X: impressão iniciada.")
        finally:
            await k.PRINTER.close()

    try:
        asyncio.run(rodar())
    except k.Refused as e:  # recusas de segurança (ocupada, nome repetido...)
        raise RuntimeError(f"Kobra X: {e}") from None


def testar_kobra(imp: dict) -> str:
    k = modulo_kobra(imp["ip"])

    async def ler():
        k.PRINTER = k.Printer(imp["ip"])
        try:
            _, estado = await k.PRINTER.fresh_state(("info",))
            return f"conectada, estado {getattr(estado.status, 'name', estado.status)}"
        finally:
            await k.PRINTER.close()
    return asyncio.run(ler())


ENVIO = {"k1": enviar_k1, "kobrax": enviar_kobra}
TESTE = {"k1": testar_k1, "kobrax": testar_kobra}


# ---------------------------------------------------------------- Firestore
def conectar_firestore():
    import firebase_admin
    from firebase_admin import credentials, firestore
    chave = BASE / CFG.get("firebase_chave", "arbel3d-chave.json")
    if not chave.exists():
        sys.exit(f"Falta a chave do Firebase: {chave.name}. Veja o LEIA-ME.")
    firebase_admin.initialize_app(credentials.Certificate(str(chave)))
    return firestore.client()


def impressora_do_pedido(p: dict) -> dict:
    imps = CFG.get("impressoras", {})
    for nome, imp in imps.items():
        if nome.strip().lower() == str(p.get("printer", "")).strip().lower():
            return {"nome": nome, **imp}
    raise RuntimeError(f"A impressora '{p.get('printer')}' não está no config.json da ponte (nomes: {', '.join(imps)}).")


def nome_arquivo(p: dict, n: int) -> str:
    base = re.sub(r"[^A-Za-z0-9 _.()+\-]", "", str(p.get("product", "mesa"))).strip()[:60] or "mesa"
    return re.sub(r"\s+", "_", f"{base} x{n} {time.strftime('%d%m-%H%M%S')}") + ".gcode"


def processar(db, ref) -> None:
    from google.cloud import firestore as gfs

    @gfs.transactional
    def pegar(tr):
        snap = ref.get(transaction=tr)
        if not snap.exists or snap.get("status") != "pendente":
            return None
        tr.update(ref, {"status": "fatiando", "msg": "Montando a mesa e fatiando…", "at": int(time.time() * 1000)})
        return snap.to_dict()

    p = pegar(db.transaction())
    if p is None:
        return
    uid = ref.parent.parent.id
    job_ref = db.collection("users").document(uid).collection("jobs").document(p["job"]) if p.get("job") else None
    log(f"Pedido {ref.id}: {p.get('qty')}x {p.get('product')} na {p.get('printer')}")
    try:
        imp = impressora_do_pedido(p)
        stl = achar_modelo(p.get("product", ""))
        verts, tris, w, d = ler_stl(stl)
        bx, by = (p.get("bed") or [imp.get("mesa_x", 220), imp.get("mesa_y", 220)])[:2]
        centros, girar, cabem = montar_grade(float(bx), float(by), w, d, float(p.get("gap", 1)), int(p.get("qty", 1)))
        if not centros:
            raise RuntimeError(f"A peça ({w:.0f}×{d:.0f} mm) não cabe na mesa de {bx}×{by} mm.")
        if len(centros) < int(p.get("qty", 1)):
            raise RuntimeError(f"Com o STL real ({w:.1f}×{d:.1f} mm) só cabem {cabem} peças, e o pedido é de {p.get('qty')}. Ajuste a quantidade no app.")
        with tempfile.TemporaryDirectory(prefix="arbel3d-") as tmp:
            pasta = Path(tmp)
            plate = pasta / "mesa.3mf"
            escrever_3mf(plate, p.get("product", "peca"), verts, tris, centros, girar)
            gcode, minutos, gramas = fatiar(imp, plate, pasta, p.get("sup", "arquivo"), p.get("ajustes"))
            nome = nome_arquivo(p, len(centros))
            ref.update({"status": "enviando", "msg": f"Fatiado: {minutos/60:.0f}h{minutos%60:02.0f} · {gramas:.0f} g. Enviando…",
                        "sliceMin": round(minutos), "sliceG": round(gramas, 1), "file": nome, "at": int(time.time() * 1000)})
            if CFG.get("so_fatiar"):
                destino = BASE / "fatiados"
                destino.mkdir(exist_ok=True)
                (destino / nome).write_bytes(gcode.read_bytes())
                ref.update({"status": "fatiado", "msg": f"Modo só fatiar: arquivo salvo em fatiados/{nome}"})
                return
            ENVIO[imp["tipo"]](imp, gcode, nome)
        agora = int(time.time() * 1000)
        ref.update({"status": "imprimindo", "msg": "Imprimindo", "at": agora})
        if job_ref:
            novo = {"status": "imprimindo", "started": agora}
            if minutos:
                novo["min"] = round(minutos)
            if gramas:
                novo["grams"] = round(gramas, 1)
            job_ref.update(novo)
        log(f"Pedido {ref.id}: imprimindo.")
    except Exception as e:  # noqa: BLE001
        msg = str(e) or type(e).__name__
        log(f"Pedido {ref.id}: ERRO {msg}\n{traceback.format_exc()}")
        ref.update({"status": "erro", "msg": msg[:500], "at": int(time.time() * 1000)})


# ---------------------------------------------------------------- otimizar custo
VARIANTES = [
    ("Perfil atual", "Como a peça é impressa hoje", {}),
    ("Camada 0,24 mm", "Mais rápida; linhas de camada um pouco mais visíveis", {"layer_height": "0.24"}),
    ("Camada 0,28 mm", "Bem mais rápida; acabamento mais grosseiro", {"layer_height": "0.28"}),
    ("Preenchimento 10%", "Menos plástico por dentro; um pouco menos rígida", {"sparse_infill_density": "10%"}),
    ("Preenchimento 5%", "Mínimo por dentro; só para peças decorativas", {"sparse_infill_density": "5%"}),
    ("2 paredes", "Paredes mais finas; menos resistente a impacto", {"wall_loops": "2"}),
    ("Equilibrado", "Camada 0,24 + preenchimento 12% + 2 paredes",
     {"layer_height": "0.24", "sparse_infill_density": "12%", "wall_loops": "2"}),
    ("Econômico", "Camada 0,28 + preenchimento 10% + 2 paredes",
     {"layer_height": "0.28", "sparse_infill_density": "10%", "wall_loops": "2"}),
]


def otimizar(db, ref) -> None:
    from google.cloud import firestore as gfs

    @gfs.transactional
    def pegar(tr):
        snap = ref.get(transaction=tr)
        if not snap.exists or snap.get("status") != "pendente":
            return None
        tr.update(ref, {"status": "otimizando", "msg": "Preparando…", "at": int(time.time() * 1000)})
        return snap.to_dict()

    p = pegar(db.transaction())
    if p is None:
        return
    log(f"Otimizando custo de {p.get('product')} ({p.get('printer')})")
    try:
        imp = impressora_do_pedido(p)
        verts, tris, w, d = ler_stl(achar_modelo(p.get("product", "")))
        base = dict(p.get("ajustes") or {})
        sup = p.get("sup", "arquivo")
        with tempfile.TemporaryDirectory(prefix="arbel3d-otim-") as tmp:
            pasta = Path(tmp)
            escrever_perfis(imp, pasta, {**base, **SUPORTE.get(sup, {})})
            atual = escrever_perfis.ultimo_processo
            fila_v, vistos = [], set()
            for nome, desc, aj in VARIANTES:
                efetivo = {k: v for k, v in aj.items() if str(atual.get(k)) != str(v)}
                marca = frozenset(efetivo.items())
                if nome != "Perfil atual" and (not efetivo or marca in vistos):
                    continue  # igual a uma versão já incluída
                vistos.add(marca)
                fila_v.append((nome, desc, {**base, **aj}))
            resultados = []
            for i, (nome, desc, aj) in enumerate(fila_v, 1):
                ref.update({"msg": f"Fatiando versão {i} de {len(fila_v)}: {nome}", "feito": i - 1, "total": len(fila_v)})
                sub = pasta / f"v{i}"
                sub.mkdir()
                plate = sub / "peca.3mf"
                escrever_3mf(plate, p.get("product", "peca"), verts, tris, [(w / 2 + 10, d / 2 + 10)], False)
                try:
                    _, minutos, gramas = fatiar(imp, plate, sub, sup, aj)
                    resultados.append({"nome": nome, "desc": desc, "ajustes": aj, "min": round(minutos, 1), "g": round(gramas, 2)})
                except Exception as e:  # noqa: BLE001
                    resultados.append({"nome": nome, "desc": desc, "ajustes": aj, "erro": str(e)[:200]})
                ref.update({"resultados": resultados})
        ref.update({"status": "pronto", "msg": "", "feito": len(fila_v), "at": int(time.time() * 1000)})
        log(f"Otimização de {p.get('product')} pronta: {len(resultados)} versões.")
    except Exception as e:  # noqa: BLE001
        msg = str(e) or type(e).__name__
        log(f"Otimização: ERRO {msg}")
        ref.update({"status": "erro", "msg": msg[:500], "at": int(time.time() * 1000)})


def rodar() -> None:
    db = conectar_firestore()
    fila: "queue.Queue" = queue.Queue()
    ouvindo: dict = {}

    def ouvir_usuarios():
        for doc in db.collection("users").list_documents():
            if doc.id in ouvindo:
                continue
            q = doc.collection("farmq").where("status", "==", "pendente")
            ouvindo[doc.id] = q.on_snapshot(lambda snaps, mudancas, t: [fila.put(s.reference) for s in snaps])
            qo = doc.collection("otimq").where("status", "==", "pendente")
            ouvindo[doc.id + ":otim"] = qo.on_snapshot(lambda snaps, mudancas, t: [fila.put(s.reference) for s in snaps])
            log(f"Ouvindo pedidos da conta {doc.id[:6]}…")

    def batimento():
        while True:
            try:
                ouvir_usuarios()
                for uid in [u for u in ouvindo if ":" not in u]:
                    db.collection("users").document(uid).collection("bridge").document("status").set(
                        {"at": int(time.time() * 1000), "versao": VERSAO, "impressoras": list(CFG.get("impressoras", {}))})
            except Exception as e:  # noqa: BLE001
                log(f"Aviso: {e}")
            time.sleep(60)

    threading.Thread(target=batimento, daemon=True).start()
    log(f"Ponte Arbel3D {VERSAO} rodando. Deixe esta janela aberta. (Ctrl+C para sair)")
    vistos: dict = {}
    while True:
        ref = fila.get()
        if time.time() - vistos.get(ref.path, 0) < 5:
            continue
        vistos[ref.path] = time.time()
        (otimizar if ref.parent.id == "otimq" else processar)(db, ref)


def testar() -> None:
    ok = True

    def item(nome, fn):
        nonlocal ok
        try:
            print(f"  OK   {nome}: {fn() or ''}")
        except Exception as e:  # noqa: BLE001
            ok = False
            print(f"  ERRO {nome}: {e}")

    print("Testando a ponte Arbel3D…")
    item("Chave do Firebase", lambda: (BASE / CFG.get("firebase_chave", "arbel3d-chave.json")).exists() or (_ for _ in ()).throw(RuntimeError("arquivo não encontrado")))
    pasta = BASE / CFG.get("pasta_modelos", "modelos")
    item("Pasta de modelos", lambda: f"{len(list(pasta.glob('*.stl')))} STL em {pasta}" if pasta.exists() else (_ for _ in ()).throw(RuntimeError(f"crie a pasta {pasta}")))
    for nome, imp in CFG.get("impressoras", {}).items():
        item(f"{nome}: fatiador e perfis", lambda imp=imp: escrever_perfis(imp, Path(tempfile.mkdtemp(prefix="arbel3d-teste-")))[2])
        item(f"{nome}: rede ({imp.get('ip')})", lambda imp=imp: TESTE[imp["tipo"]](imp))
    item("Firestore", lambda: f"{len(list(conectar_firestore().collection('users').list_documents()))} conta(s) com dados")
    print("Tudo certo!" if ok else "Corrija os itens com ERRO e rode o teste de novo.")


if __name__ == "__main__":
    if "--testar" in sys.argv:
        testar()
    else:
        try:
            rodar()
        except KeyboardInterrupt:
            log("Ponte encerrada.")
