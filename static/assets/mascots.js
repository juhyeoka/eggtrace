(() => {
  'use strict';
  const scene = document.querySelector('.mascots');
  const photo = document.querySelector('.hero-media img');
  if (!scene || !photo || !CSS.supports('width', '1cqw')) return;
  const reduced = matchMedia('(prefers-reduced-motion:reduce)');
  const reveal = () => { scene.hidden = !photo.naturalWidth; };
  photo.addEventListener('load', reveal);
  photo.addEventListener('error', reveal);
  if (photo.complete) reveal();

  if ('IntersectionObserver' in window) {
    // Ignore the strip behind the sticky navigation when leaving the photo.
    new IntersectionObserver(([entry]) => {
      scene.classList.toggle('resting', entry.intersectionRatio < .1);
    }, {rootMargin:'-112px 0px 0px', threshold:.1}).observe(scene);
  }

  // Keep the idle posture under the greeting so it resumes without a jump.
  const hen = ['rotate(0deg)', 'rotate(-3deg)', 'rotate(2deg) translateY(1%)', 'rotate(-1deg)', 'rotate(0deg)'];
  const chick = ['translateY(0)', 'translateY(-1.8%) rotate(5deg)', 'translateY(0)', 'translateY(-.7%) rotate(-2deg)', 'translateY(0)'];
  for (const button of scene.querySelectorAll('button')) {
    const head = button.querySelector('.mascot-head');
    const pose = button.classList.contains('mascot-hen') ? hen : chick;
    let greeting;
    function greet() {
      if (reduced.matches || greeting?.playState === 'running') return;
      greeting = head.animate(pose.map(transform => ({transform, easing:'ease-in-out'})), {duration:780});
    }
    button.addEventListener('click', greet);
    button.addEventListener('pointerenter', e => { if (e.pointerType === 'mouse') greet(); });
    button.addEventListener('focus', () => { if (button.matches(':focus-visible')) greet(); });
  }
})();
