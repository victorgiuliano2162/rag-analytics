import DOMPurify from "dompurify";
import MarkdownIt from "markdown-it";

const md = new MarkdownIt({
  html: false,
  linkify: true,
  breaks: true,
});

// Garante atributos seguros em links externos
const defaultLinkOpen =
  md.renderer.rules.link_open ??
  ((tokens, idx, options, _env, self) => self.renderToken(tokens, idx, options));

md.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  const token = tokens[idx];
  if (token) {
    token.attrSet("target", "_blank");
    token.attrSet("rel", "noopener noreferrer");
  }
  return defaultLinkOpen(tokens, idx, options, env, self);
};

/**
 * Renderiza Markdown sanitizado com DOMPurify e transforma citações válidas [n] em chips clicáveis.
 */
export function renderSafeMarkdown(text: string, maxSourceN: number): string {
  const rawHtml = md.render(text);
  const sanitized = DOMPurify.sanitize(rawHtml, {
    USE_PROFILES: { html: true },
    ADD_ATTR: ["target", "rel"],
  });

  // Substitui marcadores [n] correspondentes a fontes existentes fora de tags HTML
  return sanitized.replace(/\[(\d+)\]/g, (full, numStr: string) => {
    const n = Number.parseInt(numStr, 10);
    if (Number.isNaN(n) || n < 1 || n > maxSourceN) {
      return full;
    }
    return `<button type="button" class="citation-chip" data-cite="${n}" title="Ver fonte [${n}]">[${n}]</button>`;
  });
}
