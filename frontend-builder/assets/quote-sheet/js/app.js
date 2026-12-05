// 进场效果：只挂已可见内容的轻微上移，不用 opacity:0 当默认态。
// 无 JS 时样式表里没有 html.js 前缀的规则，内容完整可见。
// 观察器另加兜底：无论 IntersectionObserver 是否触发，2.5 秒后全部显形。

(function () {
  var targets = document.querySelectorAll(
    ".lede, .rate, .refuse__inner, .how__steps > li, .surcharge__table, .contact__inner"
  );

  Array.prototype.forEach.call(targets, function (el) {
    el.classList.add("reveal");
  });

  function showAll() {
    Array.prototype.forEach.call(targets, function (el) {
      el.classList.add("is-in");
    });
  }

  if (!("IntersectionObserver" in window)) {
    showAll();
    return;
  }

  var io = new IntersectionObserver(
    function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-in");
          io.unobserve(entry.target);
        }
      });
    },
    { rootMargin: "0px 0px -8% 0px" }
  );

  Array.prototype.forEach.call(targets, function (el) {
    io.observe(el);
  });

  window.setTimeout(showAll, 2500);
})();
