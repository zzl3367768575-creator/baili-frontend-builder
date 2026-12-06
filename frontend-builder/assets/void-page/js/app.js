/* 留白模板的唯一脚本：把 .js 挂到根元素上，并在滚过首屏一半时把「往下」淡掉。
   没有脚本也要能整页读完——所以任何「靠 JS 才显示」的写法都不写在这里。

   这里原来是 window scroll 里直接写 style.opacity：滚动事件一秒几十次，
   每次都触发布局读取，等于用最贵的方式做一件最轻的事。
   改成 IntersectionObserver 观察首屏本身：它露出不到 45% 时就说明读者已经往下走了。
   只改 opacity 和 pointer-events，两个都在合成层上，不掉帧。 */
(function () {
  'use strict';

  document.documentElement.classList.add('js');

  var hero = document.querySelector('.hero');
  var more = document.querySelector('.hero__more');
  if (!hero || !more) return;

  // 老浏览器没有 IO：保持常显，不做降级动画——看不见比没有动画严重。
  if (!('IntersectionObserver' in window)) return;

  var setVisible = function (visible) {
    more.style.opacity = visible ? '1' : '0';
    more.style.pointerEvents = visible ? 'auto' : 'none';
  };

  var io = new IntersectionObserver(
    function (entries) {
      entries.forEach(function (entry) {
        setVisible(entry.intersectionRatio >= 0.45);
      });
    },
    { threshold: [0.4, 0.45, 0.5] }
  );

  io.observe(hero);
})();
