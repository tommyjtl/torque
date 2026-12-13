"use strict";
// Native radio inputs keep each card group single-select and arrow-key operable.
function choiceCards(
  parent,
  label,
  options,
  selected,
  change,
  { groupName = label, artwork } = {},
) {
  const field = document.createElement("fieldset");
  field.className = "card-field";
  const legend = document.createElement("legend");
  legend.textContent = label;
  const row = document.createElement("div");
  row.className = "card-row";
  field.append(legend, row);
  const name = parent.id + "-" + groupName;
  for (const [value, caption] of options) {
    const card = document.createElement("label");
    card.className = "choice-card";
    const input = document.createElement("input");
    input.type = "radio";
    input.name = name;
    input.value = String(value);
    input.checked = String(value) === String(selected);
    const face = document.createElement("span");
    if (artwork) {
      const icon = document.createElement("i");
      icon.innerHTML = artwork(value);
      face.append(icon);
    }
    face.append(caption);
    input.addEventListener("change", () => {
      change(value);
      if (!input.isConnected) {
        const match = document.getElementsByName(name);
        Array.from(match)
          .find((item) => item.checked)
          ?.focus({ preventScroll: true });
      }
    });
    card.append(input, face);
    row.append(card);
  }
  parent.append(field);
}
