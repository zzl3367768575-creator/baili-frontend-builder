/* 留白模板的唯一脚本：把 .js 挂到根元素上，并减掉移动端地址栏的高度差。
   没有脚本也要能整页读完——所以任何"靠 JS 才显示"的写法都不写在这里。 */
(function () {
  'use strict';

  document.documentElement.classList.add('js');

  var more = document.querySelector('.hero__more');
  if (!more) return;

  // 滚过首屏一半就把"往下"淡掉，别让它一直挂在那儿当固定装饰
  var onScroll = function () {
    var passed = window.scrollY > window.innerHeight * 0.45;
    more.style.opacity = passed ? '0' : '1';
    more.style.pointerEvents = passed ? 'none' : 'auto';
  };

  window.addEventListener('scroll', onScroll, { passive: true });
  onScroll();
})();
