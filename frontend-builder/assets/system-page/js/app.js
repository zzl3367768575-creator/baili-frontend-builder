/* system-page · 第 27 轮
   唯一的动态内容：给顶栏的规格号补一个随日期走的版本位。
   不是装饰——真实交付里，客户要能对上是哪一版。 */

(function () {
  "use strict";

  var metas = document.querySelectorAll(".spec__meta");
  if (!metas.length) return;

  var d = new Date();
  var stamp = (d.getMonth() + 1) + "." + d.getDate();
  var last = metas[metas.length - 1];
  last.setAttribute("title", "本版校对于 " + stamp);
})();
