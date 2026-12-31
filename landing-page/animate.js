// Without this script, or on a device that asks for reduced motion, the page is simply shown still.
if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
  document.documentElement.classList.add("motion");
  const seen = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("in");
      seen.unobserve(entry.target);
    }
  }, { threshold: 0.2 });
  for (const element of document.querySelectorAll("[data-reveal]")) seen.observe(element);
}
