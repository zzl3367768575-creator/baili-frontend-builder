// 后台模板示例：mock 数据 + 表格渲染 + 分页 + 弹窗 + 移动端菜单
// 接入真实接口时，把 loadProjects 替换为请求逻辑，保留加载/失败/空状态。

const PAGE_SIZE = 6;

const STATUS_CLASS = {
  "进行中": "status--doing",
  "待审核": "status--review",
  "已完成": "status--done",
};

// 接入接口时：替换为接口返回数据，字段保持 name / owner / status / updatedAt
let projects = [
  { name: "智慧园区看板", owner: "张智霖", status: "进行中", updatedAt: "2026-12-05 10:24" },
  { name: "罐箱管理系统", owner: "李航", status: "进行中", updatedAt: "2026-12-04 18:02" },
  { name: "警考辅助练习", owner: "王芳", status: "待审核", updatedAt: "2026-12-04 15:40" },
  { name: "非遗短剧官网", owner: "赵琳", status: "进行中", updatedAt: "2026-12-03 09:18" },
  { name: "赛事报名落地页", owner: "陈晨", status: "已完成", updatedAt: "2026-12-02 17:55" },
  { name: "成员权限配置", owner: "刘洋", status: "待审核", updatedAt: "2026-12-02 11:30" },
  { name: "数据统计图表", owner: "孙悦", status: "进行中", updatedAt: "2026-12-01 14:12" },
  { name: "消息通知中心", owner: "周涛", status: "已完成", updatedAt: "2026-11-30 16:48" },
  { name: "文件上传组件", owner: "吴敏", status: "进行中", updatedAt: "2026-11-30 10:05" },
  { name: "操作日志查询", owner: "郑爽", status: "待审核", updatedAt: "2026-11-29 13:37" },
  { name: "移动端适配改版", owner: "冯远", status: "已完成", updatedAt: "2026-11-28 19:20" },
  { name: "首页视觉升级", owner: "何静", status: "进行中", updatedAt: "2026-11-28 08:56" },
];

let currentPage = 1;

const tableBody = document.getElementById("tableBody");
const pageInfo = document.getElementById("pageInfo");
const prevPage = document.getElementById("prevPage");
const nextPage = document.getElementById("nextPage");
const modalMask = document.getElementById("modalMask");
const projectForm = document.getElementById("projectForm");

function renderTable() {
  const totalPages = Math.max(1, Math.ceil(projects.length / PAGE_SIZE));
  currentPage = Math.min(currentPage, totalPages);

  const start = (currentPage - 1) * PAGE_SIZE;
  const pageItems = projects.slice(start, start + PAGE_SIZE);

  if (pageItems.length === 0) {
    // 空状态也走 class，不要内联 style：模板里出现一次内联样式，
    // 抄它的人就会在内联样式里继续写下去。
    tableBody.innerHTML = '<tr><td colspan="5" class="empty">还没有项目，点右上角新建一个</td></tr>';
  } else {
    tableBody.innerHTML = pageItems
      .map(function (item) {
        const statusClass = STATUS_CLASS[item.status] || "status--doing";
        return (
          "<tr>" +
          `<td>${escapeHtml(item.name)}</td>` +
          `<td>${escapeHtml(item.owner)}</td>` +
          `<td><span class="status ${statusClass}">${escapeHtml(item.status)}</span></td>` +
          `<td>${escapeHtml(item.updatedAt)}</td>` +
          '<td><button type="button" class="link-btn">编辑</button>' +
          '<button type="button" class="link-btn">删除</button></td>' +
          "</tr>"
        );
      })
      .join("");
  }

  pageInfo.textContent = `第 ${currentPage} / ${totalPages} 页`;
  prevPage.disabled = currentPage <= 1;
  nextPage.disabled = currentPage >= totalPages;
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text == null ? "" : String(text);
  return div.innerHTML;
}

function changePage(delta) {
  currentPage += delta;
  renderTable();
}

// 弹窗控制
function openModal() {
  modalMask.hidden = false;
}

function closeModal() {
  modalMask.hidden = true;
  projectForm.reset();
}

// 移动端菜单
const layout = document.querySelector(".layout");
const menuToggle = document.getElementById("menuToggle");

function toggleMenu() {
  layout.classList.toggle("sidebar-open");
}

function closeMenu() {
  layout.classList.remove("sidebar-open");
}

// 事件绑定
prevPage.addEventListener("click", function () { changePage(-1); });
nextPage.addEventListener("click", function () { changePage(1); });

document.getElementById("openModal").addEventListener("click", openModal);
document.getElementById("closeModal").addEventListener("click", closeModal);
document.getElementById("cancelModal").addEventListener("click", closeModal);
modalMask.addEventListener("click", function (event) {
  if (event.target === modalMask) closeModal();
});

menuToggle.addEventListener("click", toggleMenu);
document.getElementById("sidebarMask").addEventListener("click", closeMenu);
// 小屏点完导航要顺手收起抽屉：锚点已经跳走了，抽屉还盖在上面等于没跳。
document.querySelectorAll(".sidebar__item").forEach(function (item) {
  item.addEventListener("click", closeMenu);
});

// 提交前自己再校验一遍。
// 原生 required 现在只是兜底——错误提示位是 hidden 的，填错了得有人把它拿出来，
// 否则用户只看到输入框变红，不知道红在哪、该填什么。
// 屏幕阅读器靠 aria-describedby 找到那一行，所以这里是"把描述拿出来"，
// 不只是"把边框染红"。
projectForm.addEventListener("submit", function (event) {
  event.preventDefault();
  let firstBad = null;
  projectForm.querySelectorAll("[required]").forEach(function (field) {
    const errId = field.getAttribute("aria-describedby");
    const err = errId ? document.getElementById(errId) : null;
    const empty = !field.value.trim();
    if (empty) {
      field.setAttribute("aria-invalid", "true");
      if (err) err.hidden = false;
      if (!firstBad) firstBad = field;
    } else {
      field.removeAttribute("aria-invalid");
      if (err) err.hidden = true;
    }
  });
  if (firstBad) {
    firstBad.focus();
    return;
  }
  const formData = new FormData(projectForm);
  projects.unshift({
    name: formData.get("name"),
    owner: formData.get("owner"),
    status: formData.get("status"),
    updatedAt: new Date().toLocaleString("zh-CN", { hour12: false }),
  });
  currentPage = 1;
  renderTable();
  projectForm.reset();
  projectForm.querySelectorAll("[aria-invalid]").forEach(function (f) {
    f.removeAttribute("aria-invalid");
  });
  projectForm.querySelectorAll(".field__err").forEach(function (e) { e.hidden = true; });
  closeModal();
});

document.addEventListener("keydown", function (event) {
  if (event.key === "Escape") {
    closeModal();
    closeMenu();
  }
});

renderTable();
