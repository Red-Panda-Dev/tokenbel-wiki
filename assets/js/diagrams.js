import { mount } from "pele";

const lineSketch = document.getElementById("pele-sketch-line");

for (const [index, container] of document.querySelectorAll("[data-mermaid]").entries()) {
  const source = container.textContent.trim();
  mount(container, source, {
    zoom: false,
    onRender() {
      const svg = container.querySelector("svg.pele");
      if (!svg || !lineSketch) return;

      // Percentage filter bounds must resolve against this diagram, not the hidden definitions SVG.
      const sketch = lineSketch.cloneNode(true);
      sketch.id = `pele-sketch-line-${index}`;
      if (svg.querySelector(`#${sketch.id}`)) return;
      const defs = document.createElementNS(svg.namespaceURI, "defs");
      defs.append(sketch);
      svg.prepend(defs);
      for (const shape of svg.querySelectorAll(".pele-edges, .pele-cluster > rect")) {
        shape.setAttribute("filter", `url(#${sketch.id})`);
      }
    },
    onError(error) {
      // Keep the labels and connections readable even for an unsupported block.
      container.textContent = source;
      console.warn("Не удалось отобразить схему:", error);
    },
  });
}
