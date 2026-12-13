"""Parser de diagramas Mermaid (flowchart, sequenceDiagram, stateDiagram) para linguagem natural."""

import re
from dataclasses import dataclass

_FLOW_HEADER_RE = re.compile(r"^(flowchart|graph)\s*(TD|TB|BT|LR|RL)?\s*$", re.IGNORECASE)
_SEQ_HEADER_RE = re.compile(r"^sequenceDiagram\b", re.IGNORECASE)
_STATE_HEADER_RE = re.compile(r"^stateDiagram(?:-v2)?\b", re.IGNORECASE)

_DIR_NAMES: dict[str, str] = {
    "TD": "de cima para baixo",
    "TB": "de cima para baixo",
    "BT": "de baixo para cima",
    "LR": "da esquerda para a direita",
    "RL": "da direita para a esquerda",
}

# Arestas flowchart: A[Label] -->|Cond| B{Decisão}  ou  A -- texto --> B
_FLOW_EDGE_PIPE_RE = re.compile(
    r"^\s*(?P<src>.+?)\s*(?P<arrow>-->|-\.->|==>|---)\s*(?:\|(?P<lbl>[^|]+)\|)?\s*(?P<dst>.+?)\s*$"
)
_FLOW_EDGE_INLINE_RE = re.compile(
    r"^\s*(?P<src>.+?)\s*(?:--\s*(?P<lbl1>[^->]+?)\s*-->|-\.\s*(?P<lbl2>[^.>]+?)\s*\.->|==\s*(?P<lbl3>[^=>]+?)\s*==>)\s*(?P<dst>.+?)\s*$"
)
_SUBGRAPH_RE = re.compile(
    r'^\s*subgraph\s+(?:(?P<id>[A-Za-z0-9_-]+)\s*\["?(?P<title>[^"\]]+)"?\]|"?(?P<only>[^"]+)"?)\s*$'
)
_SEQ_PARTICIPANT_RE = re.compile(
    r'^\s*(?:participant|actor)\s+(?P<id>[A-Za-z0-9_.-]+)(?:\s+as\s+"?(?P<alias>[^"]+)"?)?\s*$',
    re.IGNORECASE,
)
_SEQ_MSG_RE = re.compile(
    r"^\s*(?P<src>[A-Za-z0-9_.-]+)\s*(?P<arrow>->>|-->>|->|-->|-x|--x)\s*[+-]?(?P<dst>[A-Za-z0-9_.-]+)\s*:\s*(?P<msg>.+?)\s*$"
)
_STATE_TRANS_RE = re.compile(
    r"^\s*(?P<src>\[\*\]|[A-Za-z0-9_.-]+)\s*-->\s*(?P<dst>\[\*\]|[A-Za-z0-9_.-]+)(?:\s*:\s*(?P<evt>.+))?\s*$"
)
_STATE_ALIAS_RE = re.compile(r'^\s*state\s+"(?P<label>[^"]+)"\s+as\s+(?P<id>[A-Za-z0-9_.-]+)\s*$')


@dataclass(slots=True)
class MermaidDescription:
    """Descrição em linguagem natural e metadados extraídos de um diagrama Mermaid."""

    diagram_type: str
    supported: bool
    description: str
    raw: str


@dataclass(slots=True)
class _NodeInfo:
    node_id: str
    label: str
    shape: str  # rect | decision | rounded | circle | subroutine | db | plain


def _parse_node_token(token: str, registry: dict[str, _NodeInfo]) -> _NodeInfo:
    """Extrai id, rótulo e forma de um token de nó Mermaid e atualiza o registro."""
    raw = token.strip().rstrip(";")
    shapes: list[tuple[str, str, str]] = [
        ("((", "))", "circle"),
        ("[[", "]]", "subroutine"),
        ("[(", ")]", "db"),
        ("([", "])", "rounded"),
        ("{", "}", "decision"),
        ("[", "]", "rect"),
        ("(", ")", "rounded"),
    ]
    for open_tok, close_tok, shape_name in shapes:
        idx = raw.find(open_tok)
        if idx > 0 and raw.endswith(close_tok):
            node_id = raw[:idx].strip()
            inner = raw[idx + len(open_tok) : -len(close_tok)].strip().strip('"')
            info = _NodeInfo(node_id=node_id, label=inner or node_id, shape=shape_name)
            registry[node_id] = info
            return info
    clean_id = raw.strip('"')
    if clean_id in registry:
        return registry[clean_id]
    info = _NodeInfo(node_id=clean_id, label=clean_id, shape="plain")
    registry[clean_id] = info
    return info


def _format_node_ref(info: _NodeInfo) -> str:
    suffix = " (decisão)" if info.shape == "decision" else ""
    return f"“{info.label}”{suffix}"


def describe_mermaid(code: str, *, title_hint: str = "") -> MermaidDescription:
    """Converte código Mermaid em texto descritivo para indexação semântica e lexical."""
    cleaned_lines = [
        ln.strip()
        for ln in code.strip().splitlines()
        if ln.strip() and not ln.strip().startswith("%%")
    ]
    if not cleaned_lines:
        return MermaidDescription(
            diagram_type="unknown",
            supported=False,
            description=title_hint or "Diagrama vazio.",
            raw=code.strip(),
        )

    header = cleaned_lines[0]
    flow_m = _FLOW_HEADER_RE.match(header)
    if flow_m:
        direction_code = (flow_m.group(2) or "TD").upper()
        return _describe_flowchart(
            cleaned_lines[1:],
            direction=_DIR_NAMES.get(direction_code, "de cima para baixo"),
            title_hint=title_hint,
            raw=code.strip(),
        )

    if _SEQ_HEADER_RE.match(header):
        return _describe_sequence(cleaned_lines[1:], title_hint=title_hint, raw=code.strip())

    if _STATE_HEADER_RE.match(header):
        return _describe_state(cleaned_lines[1:], title_hint=title_hint, raw=code.strip())

    diag_type = header.split()[0]
    prefix = (
        f"Diagrama “{title_hint}” ({diag_type}).\n" if title_hint else f"Diagrama ({diag_type}).\n"
    )
    return MermaidDescription(
        diagram_type=diag_type,
        supported=False,
        description=f"{prefix}{code.strip()}",
        raw=code.strip(),
    )


def _describe_flowchart(
    body_lines: list[str],
    *,
    direction: str,
    title_hint: str,
    raw: str,
) -> MermaidDescription:
    registry: dict[str, _NodeInfo] = {}
    steps: list[str] = []
    current_subgraph: str | None = None

    for line in body_lines:
        if line.lower().startswith(("classdef ", "class ", "style ", "linkstyle ", "click ")):
            continue
        if line.lower() == "end":
            current_subgraph = None
            continue
        sg = _SUBGRAPH_RE.match(line)
        if sg:
            current_subgraph = (
                sg.group("title") or sg.group("only") or sg.group("id") or ""
            ).strip()
            steps.append(f"Etapa/Subfluxo “{current_subgraph}”:")
            continue

        inline_m = _FLOW_EDGE_INLINE_RE.match(line)
        if inline_m:
            src = _parse_node_token(inline_m.group("src"), registry)
            dst = _parse_node_token(inline_m.group("dst"), registry)
            lbl = (
                inline_m.group("lbl1") or inline_m.group("lbl2") or inline_m.group("lbl3") or ""
            ).strip()
            steps.append(_format_edge_sentence(src, dst, lbl, current_subgraph))
            continue

        pipe_m = _FLOW_EDGE_PIPE_RE.match(line)
        if pipe_m:
            src = _parse_node_token(pipe_m.group("src"), registry)
            dst = _parse_node_token(pipe_m.group("dst"), registry)
            lbl = (pipe_m.group("lbl") or "").strip()
            steps.append(_format_edge_sentence(src, dst, lbl, current_subgraph))
            continue

        # Definição isolada de nó
        _parse_node_token(line, registry)

    header_title = f"Fluxo “{title_hint}”" if title_hint else "Fluxo"
    intro = f"{header_title} (flowchart, {direction})."
    if not steps and registry:
        nodes_txt = ", ".join(_format_node_ref(n) for n in registry.values())
        body = f"- Elementos do fluxo: {nodes_txt}."
    else:
        body = "\n".join(steps)
    return MermaidDescription(
        diagram_type="flowchart",
        supported=True,
        description=f"{intro}\n{body}".strip(),
        raw=raw,
    )


def _format_edge_sentence(
    src: _NodeInfo,
    dst: _NodeInfo,
    label: str,
    subgraph: str | None,
) -> str:
    indent = "  - " if subgraph else "- "
    if label:
        src_txt = _format_node_ref(src)
        dst_txt = _format_node_ref(dst)
        return f"{indent}De {src_txt}, quando “{label}”, vai para {dst_txt}."
    return f"{indent}De {_format_node_ref(src)} vai para {_format_node_ref(dst)}."


def _describe_sequence(body_lines: list[str], *, title_hint: str, raw: str) -> MermaidDescription:
    aliases: dict[str, str] = {}
    steps: list[str] = []
    for line in body_lines:
        pm = _SEQ_PARTICIPANT_RE.match(line)
        if pm:
            pid = pm.group("id")
            aliases[pid] = (pm.group("alias") or pid).strip()
            continue
        mm = _SEQ_MSG_RE.match(line)
        if mm:
            src_name = aliases.get(mm.group("src"), mm.group("src"))
            dst_name = aliases.get(mm.group("dst"), mm.group("dst"))
            msg = mm.group("msg").strip()
            arrow = mm.group("arrow")
            verb = "responde" if arrow.startswith("--") else "envia"
            steps.append(f"- {src_name} {verb} “{msg}” para {dst_name}.")

    header = f"Diagrama de sequência “{title_hint}”." if title_hint else "Diagrama de sequência."
    body = "\n".join(steps) if steps else raw
    return MermaidDescription(
        diagram_type="sequenceDiagram",
        supported=True,
        description=f"{header}\n{body}".strip(),
        raw=raw,
    )


def _describe_state(body_lines: list[str], *, title_hint: str, raw: str) -> MermaidDescription:
    aliases: dict[str, str] = {"[*]": "Início/Fim"}
    steps: list[str] = []
    for line in body_lines:
        am = _STATE_ALIAS_RE.match(line)
        if am:
            aliases[am.group("id")] = am.group("label").strip()
            continue
        tm = _STATE_TRANS_RE.match(line)
        if tm:
            src = aliases.get(tm.group("src"), tm.group("src"))
            dst = aliases.get(tm.group("dst"), tm.group("dst"))
            evt = (tm.group("evt") or "").strip()
            if tm.group("src") == "[*]":
                steps.append(
                    f"- Estado inicial entra em “{dst}”."
                    if not evt
                    else f"- Inicia em “{dst}” ({evt})."
                )
            elif tm.group("dst") == "[*]":
                steps.append(
                    f"- De “{src}” encerra o ciclo."
                    if not evt
                    else f"- De “{src}”, ao ocorrer “{evt}”, encerra."
                )
            elif evt:
                steps.append(f"- De “{src}”, ao ocorrer “{evt}”, transita para “{dst}”.")
            else:
                steps.append(f"- De “{src}” transita para “{dst}”.")

    header = f"Diagrama de estados “{title_hint}”." if title_hint else "Diagrama de estados."
    body = "\n".join(steps) if steps else raw
    return MermaidDescription(
        diagram_type="stateDiagram",
        supported=True,
        description=f"{header}\n{body}".strip(),
        raw=raw,
    )
