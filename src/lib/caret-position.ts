/**
 * Return the (x, y) pixel coordinates of the caret inside a textarea.
 *
 * Uses the well-known mirrored-div technique: clone the textarea's layout
 * into a hidden div, insert a marker span at the caret position, read the
 * marker's offset. Vendored locally because the historical package
 * `textarea-caret-position` is unmaintained (unpublished 11+ years).
 *
 * Origin: public-domain mirrored-div technique (component/textarea-caret-position),
 * adapted for TypeScript and Flopsy's needs.
 */

const PROPERTIES: (keyof CSSStyleDeclaration)[] = [
  "direction",
  "boxSizing",
  "width",
  "height",
  "overflowX",
  "overflowY",
  "borderTopWidth",
  "borderRightWidth",
  "borderBottomWidth",
  "borderLeftWidth",
  "borderStyle",
  "paddingTop",
  "paddingRight",
  "paddingBottom",
  "paddingLeft",
  "fontStyle",
  "fontVariant",
  "fontWeight",
  "fontStretch",
  "fontSize",
  "fontSizeAdjust",
  "lineHeight",
  "fontFamily",
  "textAlign",
  "textTransform",
  "textIndent",
  "textDecoration",
  "letterSpacing",
  "wordSpacing",
  "tabSize",
  "MozTabSize" as keyof CSSStyleDeclaration,
];

export interface CaretCoordinates {
  top: number;
  left: number;
  height: number;
}

export function getCaretCoordinates(
  element: HTMLTextAreaElement,
  position: number,
): CaretCoordinates {
  const div = document.createElement("div");
  div.id = "input-textarea-caret-position-mirror-div";
  document.body.appendChild(div);

  const style = div.style;
  const computed = window.getComputedStyle(element);

  style.whiteSpace = "pre-wrap";
  style.wordWrap = "break-word";
  style.position = "absolute";
  style.visibility = "hidden";

  for (const prop of PROPERTIES) {
    const value = computed[prop];
    if (value != null) {
      (style as any)[prop] = value;
    }
  }

  div.textContent = element.value.substring(0, position);

  const span = document.createElement("span");
  span.textContent = element.value.substring(position) || ".";
  div.appendChild(span);

  const coordinates: CaretCoordinates = {
    top: span.offsetTop + parseInt(computed.borderTopWidth, 10),
    left: span.offsetLeft + parseInt(computed.borderLeftWidth, 10),
    height: parseInt(computed.lineHeight, 10),
  };

  document.body.removeChild(div);
  return coordinates;
}
