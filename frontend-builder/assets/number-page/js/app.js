// 巨型数字模板的唯一脚本：把数字「结」出来，把账本一条条放下。
//
// 这一页的全部内容是「一本账」，所以动效也只有一个动作：结账。
// 1) 91 从 0 走上去，1200ms 走完定格 —— 账是一笔笔结的，不是印上去的
// 2) 三行账本靠 IntersectionObserver 错峰落下来，进来一次就不再回放
//
// 三条硬线（见 references/motion-library.md 第 2 节）：
//   只改 textContent 和 class，不碰任何布局属性；
//   无 JS 时数字还是 HTML 里写死的 91；
//   开了减弱动效就一步不动，整页直接是完成态。
(function () {
  'use strict';

  document.documentElement.classList.add('js');

  var reduce = window.matchMedia
    ? window.matchMedia('(prefers-reduced-motion: reduce)')
    : { matches: false };

  // ---- 1. 91 从 0 走上去 ----
  var num = document.querySelector('.hero__num');
  if (num && !reduce.matches) {
    var target = parseInt(num.textContent, 10);

    if (target > 0) {
      var dur = 1200;
      var t0 = null;
      var settled = false;

      var settle = function () {
        if (settled) return;
        settled = true;
        num.textContent = String(target);
      };

      var step = function (now) {
        if (t0 === null) t0 = now;
        var p = Math.min((now - t0) / dur, 1);
        var e = 1 - Math.pow(1 - p, 3); // ease-out，和 CSS 里那条 cubic-bezier 同族
        num.textContent = String(Math.round(target * e));
        if (p < 1) {
          requestAnimationFrame(step);
        } else {
          settle();
        }
      };

      num.textContent = '0';
      requestAnimationFrame(step);

      // 无头浏览器 --disable-gpu 下 rAF 偶发整段不触发，1.6 秒必须定格，
      // 否则截图交出去的是一个「0」。
      setTimeout(settle, 1600);
    }
  }

  // ---- 2. 三行账本一条一条落下来 ----
  var rows = document.querySelectorAll('.row');
  if (!rows.length) return;

  if (!('IntersectionObserver' in window) || reduce.matches) {
    rows.forEach(function (row) {
      row.classList.add('is-in');
    });
    return;
  }

  var io = new IntersectionObserver(
    function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          entry.target.classList.add('is-in');
          io.unobserve(entry.target);
        }
      });
    },
    { rootMargin: '0px 0px -8% 0px', threshold: 0.15 }
  );

  rows.forEach(function (row) {
    io.observe(row);
  });
})();
