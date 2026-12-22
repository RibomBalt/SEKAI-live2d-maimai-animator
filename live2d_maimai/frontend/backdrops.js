// The background is a CSS layer behind the native canvases. It never enters
// the encoded RGBA or changes the model projection.
export function backdrops() {
  const matte = document.getElementById("matte");
  const picker = document.getElementById("file");
  const choose = document.getElementById("choose");
  const error = document.getElementById("localError");
  const buttons = [...document.querySelectorAll("[data-matte]")];
  let currentUrl,
    request = 0;
  function select(button, url) {
    request++;
    if (currentUrl) URL.revokeObjectURL(currentUrl);
    currentUrl = url;
    matte.style.backgroundImage = url ? 'url("' + url + '")' : "";
    matte.className = button.dataset.matte || "photo";
    error.hidden = true;
    for (const b of [...buttons, choose])
      b.setAttribute("aria-pressed", b === button);
  }
  for (const b of buttons) b.onclick = () => select(b);
  choose.onclick = () => picker.click();
  picker.onchange = async () => {
    const file = picker.files[0];
    if (!file) return;
    picker.value = "";
    const pending = ++request;
    const url = URL.createObjectURL(file);
    const image = new Image();
    image.src = url;
    try {
      await image.decode();
      if (pending === request) return select(choose, url);
    } catch {
      if (pending === request) error.hidden = false;
    }
    URL.revokeObjectURL(url);
  };
}
