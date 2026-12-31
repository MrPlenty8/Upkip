// Motion is an extra: without this script, or with it switched off, the whole page is simply shown.
{
  const root = document.documentElement;
  const toggle = document.querySelector(".motion-toggle");
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let saved = null;
  try { saved = localStorage.getItem("upkip-motion"); } catch {}

  const set = (on) => {
    root.classList.toggle("motion", on);
    toggle.textContent = on ? "Turn animations off" : "Turn animations on";
  };
  set(saved ? saved === "on" : !reduced);
  toggle.hidden = false;
  toggle.addEventListener("click", () => {
    const on = !root.classList.contains("motion");
    set(on);
    try { localStorage.setItem("upkip-motion", on ? "on" : "off"); } catch {}
  });

  const seen = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("in");
      seen.unobserve(entry.target);
    }
  }, { threshold: 0.2 });
  for (const element of document.querySelectorAll("[data-reveal]")) seen.observe(element);
}
