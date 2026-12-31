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

  for (const button of scene.querySelectorAll('button')) {
    const reaction = button.querySelector('.mascot-reaction');
    const reset = () => button.classList.remove('greeting');
    reaction.addEventListener('animationend', reset);
    reaction.addEventListener('animationcancel', reset);
    function greet() {
      if (!reduced.matches) button.classList.add('greeting');
    }
    button.addEventListener('click', greet);
    button.addEventListener('pointerenter', e => { if (e.pointerType === 'mouse') greet(); });
    button.addEventListener('focus', () => { if (button.matches(':focus-visible')) greet(); });
  }
})();
