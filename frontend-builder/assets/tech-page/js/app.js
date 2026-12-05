// 深色落地页模板：年份自动更新 + 移动端导航折叠
// 刻意只做这两件事。深色页面最容易堆动效，堆上去就是"模板味"。

const navToggle = document.getElementById("navToggle");
const navLinks = document.getElementById("navLinks");

document.getElementById("year").textContent = new Date().getFullYear();

function toggleNav() {
  const isOpen = navLinks.classList.toggle("is-open");
  navToggle.setAttribute("aria-expanded", String(isOpen));
  navToggle.setAttribute("aria-label", isOpen ? "收起菜单" : "展开菜单");
}

function closeNav() {
  navLinks.classList.remove("is-open");
  navToggle.setAttribute("aria-expanded", "false");
  navToggle.setAttribute("aria-label", "展开菜单");
}

navToggle.addEventListener("click", toggleNav);

// 点击锚点链接后收起移动端菜单
navLinks.querySelectorAll("a").forEach(function (link) {
  link.addEventListener("click", closeNav);
});

// 滚动入场：带 .reveal 的元素进来一次就永久 is-in，出去不还原。
// 不支持 IntersectionObserver 的老浏览器直接全部亮出来，不做降级动画——
// 让内容看不见比没有动画严重。
var revealTargets = document.querySelectorAll(".reveal");

if (revealTargets.length) {
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-in");
            io.unobserve(entry.target);
          }
        });
      },
      { rootMargin: "0px 0px -10% 0px", threshold: 0.06 }
    );

    revealTargets.forEach(function (el) {
      io.observe(el);
    });
  } else {
    revealTargets.forEach(function (el) {
      el.classList.add("is-in");
    });
  }
}
