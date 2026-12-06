/* 本周模板的唯一脚本：把 .js 挂到根元素上。
   报纸页不靠脚本渲染任何内容——脚本挂了也要能整页读完，
   这也是密排页唯一的"降级"保障。 */
(function () {
  'use strict';

  document.documentElement.classList.add('js');
})();
