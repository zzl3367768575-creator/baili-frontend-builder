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
