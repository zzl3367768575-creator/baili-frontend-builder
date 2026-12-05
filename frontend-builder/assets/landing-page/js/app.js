// 落地页模板示例：年份自动更新 + 移动端导航折叠

const navToggle = document.getElementById("navToggle");
const navLinks = document.getElementById("navLinks");

// 自动填充当前年份
document.getElementById("year").textContent = new Date().getFullYear();

function toggleNav() {
  const isOpen = navLinks.classList.toggle("is-open");
  navToggle.setAttribute("aria-expanded", String(isOpen));
  navToggle.setAttribute("aria-label", isOpen ? "收起菜单" : "展开菜单");
}

function closeNav() {
  navLinks.classList.remove("is-open");
  navToggle.setAttribute("aria-expanded", "false");
}

navToggle.addEventListener("click", toggleNav);

// 点击锚点链接后收起移动端菜单
navLinks.querySelectorAll("a").forEach(function (link) {
  link.addEventListener("click", closeNav);
});
