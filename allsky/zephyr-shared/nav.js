/*
  zephyr.ecafe.org site bar, served at /_site/nav.js.
  A tab page includes <nav id="zs-nav" class="zs-nav" data-current="<id>">
  and this script fills it with the brand and the tab list below. Adding a tab
  is one line here plus its route; no tab page changes.
*/
(function () {
  var TABS = [
    { id: "allsky", href: "/allsky/", label: "All-sky" },
    { id: "weather", href: "/weather/", label: "Weather" },
    { id: "nestbox", href: "/nestbox/", label: "Nest box" }
  ];

  function el(tag, attrs, text) {
    var e = document.createElement(tag);
    for (var k in attrs) e.setAttribute(k, attrs[k]);
    if (text) e.textContent = text;
    return e;
  }

  function build() {
    var nav = document.getElementById("zs-nav");
    if (!nav) return;
    var current = nav.getAttribute("data-current");
    var inner = el("div", { "class": "zs-inner" });
    var brand = el("a", { "class": "zs-brand", href: "/" }, "Zephyr");
    brand.appendChild(el("span", {}, "near Cambridge, UK"));
    inner.appendChild(brand);
    var list = el("ul", { "class": "zs-tabs" });
    TABS.forEach(function (t) {
      var a = el("a", { href: t.href }, t.label);
      if (t.id === current) a.setAttribute("aria-current", "page");
      var li = el("li", {});
      li.appendChild(a);
      list.appendChild(li);
    });
    inner.appendChild(list);
    nav.replaceChildren(inner);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", build);
  else build();
})();
