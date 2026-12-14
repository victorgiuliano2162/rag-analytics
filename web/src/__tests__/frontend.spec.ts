import { describe, expect, it } from "vitest";
import { parseSseBuffer } from "../api/chatStream";
import { renderSafeMarkdown } from "../utils/markdown";

describe("parseSseBuffer", () => {
  it("reconstrói eventos SSE cortados no meio entre dois pacotes de rede", () => {
    const chunk1 = 'event: sources\ndata: {"sources":[{"n":1';
    const r1 = parseSseBuffer(chunk1);
    expect(r1.events).toHaveLength(0);
    expect(r1.remainder).toBe(chunk1);

    const chunk2 = ',"title":"Cadastro"}]}\n\nevent: token\ndata: {"text":"Olá';
    const r2 = parseSseBuffer(r1.remainder + chunk2);
    expect(r2.events).toHaveLength(1);
    expect(r2.events[0]?.event).toBe("sources");
    expect(JSON.parse(r2.events[0]?.data ?? "{}")).toEqual({
      sources: [{ n: 1, title: "Cadastro" }],
    });

    const r3 = parseSseBuffer(r2.remainder + '"}\n\n');
    expect(r3.events).toHaveLength(1);
    expect(r3.events[0]?.event).toBe("token");
    expect(r3.remainder).toBe("");
  });
});

describe("renderSafeMarkdown", () => {
  it("neutraliza HTML/XSS malicioso e converte apenas citações válidas em chips", () => {
    const unsafe =
      'Acesse **Cadastros > Clientes** [1] e salve [9]. [link](javascript:alert(1)) <img src=x onerror="alert(1)"><script>alert(2)</script>';
    const html = renderSafeMarkdown(unsafe, 3);
    const container = document.createElement("div");
    container.innerHTML = html;

    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("a")).toBeNull();
    expect(container.querySelector('button[data-cite="1"]')).not.toBeNull();
    expect(container.querySelector('button[data-cite="9"]')).toBeNull();
    expect(container.textContent).toContain("[9]");
  });
});
