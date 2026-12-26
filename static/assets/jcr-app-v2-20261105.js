(() => {
  'use strict';
  const data = JSON.parse(document.getElementById('report-data').textContent);
  const $ = id => document.getElementById(id);
  const text = (id, value) => { $(id).textContent = value; };
  const clock = value => {
    const seconds = Math.max(0, Math.floor(value || 0));
    return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
  };
  const video = $('farm-player');
  const playButton = $('video-play');
  const videoError = $('video-error');
  const sections = [...document.querySelectorAll('[data-section]')];
  const tabs = [...document.querySelectorAll('[data-mode]')];
  const navLinks = [...document.querySelectorAll('.site-header nav a')];
  const modes = {
    farm: { title:'농장 모습', analysis:'닭들이 가장 바빴던 순간', question:'이 선은 무슨 뜻이에요?', detail:'닭들이 많이 움직이면 선이 올라가요. 점선은 영상 전체의 평균이에요.' },
    activity: { title:'움직임', description:'닭이 움직인 자리에 초록색이 보여요.', analysis:'닭들이 움직일 때', question:'초록색이 왜 깜빡여요?', detail:'닭이 걸음을 멈추면 발밑의 초록색도 사라져요. 가만히 서서 고개만 까딱일 땐 머리 쪽을 보세요.' },
    density: { title:'움직인 곳', description:'움직임이 많을수록 노란색에서 빨간색으로 바뀌어요.', analysis:'어디가 가장 북적일까요?', question:'왜 아홉 칸이에요?', detail:'영상과 같은 자리끼리 맞춰 볼 수 있게 나눴어요. 오른쪽 아래가 진해지면 영상에서도 그쪽을 보세요.' },
    pattern: { title:'움직인 방향', description:'화살표는 닭이 움직이는 쪽을 가리켜요.', analysis:'움직임이 많아진 순간', question:'화살표가 왜 엇갈려요?', detail:'나란히 걷다가도 한 마리가 돌아서면 화살표가 갈라져요. 그래프의 선은 방향에 상관없이 움직임이 많을수록 높아져요.' }
  };
  const media = data.weeklyVideo || {
    analysisUrl:'/assets/jcr-video-analysis-20261105.json?v=5-friendly',
    videos:Object.fromEntries(Object.keys(modes).map(mode => [mode, `/videos/jcr-${mode}-web-20261105.mp4?v=3-friendly`])),
    posters:Object.fromEntries(Object.keys(modes).map(mode => [mode, `/assets/jcr-${mode}-poster-v2.webp?v=4-friendly`]))
  };
  const zoneLabels = {'좌측 상단':'왼쪽 위','상단 중앙':'가운데 위','우측 상단':'오른쪽 위','좌측 중앙':'왼쪽','중앙':'가운데','우측 중앙':'오른쪽','좌측 하단':'왼쪽 아래','하단 중앙':'가운데 아래','우측 하단':'오른쪽 아래'};
  const zoneNames = Object.values(zoneLabels);
  const friendlyZone = name => zoneLabels[name] || name;
  let activeMode = 'farm';
  let analysis = null;
  let analysisFailed = false;
  let graphPoints = [];
  let mediaChange = 0;

  const certificates = {
    haccp: {
      description: '해썹이라고 읽어요. 달걀을 다루는 과정에서 어떤 위험이 있는지 미리 살피고, 정해진 단계마다 잘 관리하는지 확인해요.',
      source: 'https://www.standard.go.kr/KSCI/crtfcSystem/searchCrtfcSystemView.do?crtfcstId=0000000470&crtfcstReformNo=0000&firstChk=ok&menuId=60373&topMenuId=536&upperMenuId=537&viewPage=system'
    },
    antibiotic: {
      description: '닭에게 어떤 사료를 먹였는지, 어떻게 돌봤는지 살펴 무항생제 인증 기준에 맞는지 확인해요.',
      source: 'https://www.naqs.go.kr/hp/contents/contentsTab.do?menuId=MN20390'
    },
    sixth: {
      description: '농산물을 기르는 일에 가공, 판매, 농장 체험 같은 일을 더한 곳에서 받을 수 있어요.',
      source: 'https://xn--980b99s59h34f6tl.com/home/biz/company.cs?act=view&idx=4504'
    },
    naepo: {
      description: '홍성군의 농특산물이 함께 쓰는 이름이에요. 우리 달걀 포장에서도 이 마크를 찾을 수 있어요.',
      source: 'https://council.hongseong.go.kr/kr/speakfiveBBSview.do?flag=all&list_style=&page=17&schwrd=&uid=C38E22E0733D88B21D7A1C5CB1346289'
    }
  };

  const dialogs = [...document.querySelectorAll('dialog')];
  const openDialog = dialog => {
    dialogs.forEach(other => { if (other.open) other.close(); });
    video.pause();
    dialog.showModal();
    document.documentElement.classList.add('modal-open');
  };
  dialogs.forEach(dialog => {
    dialog.addEventListener('close', () => {
      if (!dialogs.some(other => other.open)) document.documentElement.classList.remove('modal-open');
    });
    dialog.querySelectorAll('[data-close-dialog]').forEach(button => button.addEventListener('click', () => dialog.close()));
    dialog.addEventListener('click', event => {
      if (event.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
    });
  });
  document.querySelectorAll('[data-cert]').forEach(button => button.addEventListener('click', () => {
    const certificate = certificates[button.dataset.cert];
    const title = button.dataset.certTitle;
    text('cert-dialog-title', title);
    text('cert-dialog-description', certificate.description);
    const mark = $('cert-dialog-image');
    mark.src = button.dataset.certImage;
    mark.alt = title;

    const sourceLink = $('cert-dialog-source');
    sourceLink.href = certificate.source;
    sourceLink.hidden = false;
    openDialog($('cert-dialog'));
  }));
  const notice = $('farm-notice');
  const noticeKey = 'eggtrace:farm-notice:20261105:hidden-until';
  let noticeOpened = false;
  const showNotice = () => {
    noticeOpened = true;
    openDialog(notice);
  };
  $('notice-hide').addEventListener('click', () => {
    try { localStorage.setItem(noticeKey, String(Date.now() + 86400000)); } catch { /* Closing is available without storage. */ }
    notice.close();
  });
  $('reopen-notice').addEventListener('click', showNotice);

  const friends = document.querySelectorAll('details.friend');
  friends.forEach(friend => friend.addEventListener('keydown', event => {
    if (event.key === 'Escape' && friend.open) friend.open = false;
  }));
  if ('IntersectionObserver' in window && !matchMedia('(prefers-reduced-motion:reduce)').matches) {
    const greet = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add('greet');
        greet.unobserve(entry.target);
      }
    }, {threshold:.4});
    friends.forEach(friend => greet.observe(friend));
  }

  // Leave touch, trackpad and keyboard scrolling to the browser.
  const archive = $('past-videos');
  if (!archive.hidden) {
    const list = $('archive-list');
    const prev = $('archive-prev');
    const next = $('archive-next');
    const controls = archive.querySelector('.archive-controls');
    const updateArrows = () => {
      const limit = list.scrollWidth - list.clientWidth;
      controls.hidden = limit < 2;
      prev.disabled = list.scrollLeft <= 1;
      next.disabled = list.scrollLeft >= limit - 1;
    };
    function move(direction) {
      const left = list.firstElementChild.getBoundingClientRect().left + list.scrollLeft;
      const steps = Array.from(list.children, item => item.getBoundingClientRect().left - left);
      const delta = direction > 0 ? steps.find(x => x > 2) : steps.reverse().find(x => x < -2);
      list.scrollBy({left: delta ?? direction * list.clientWidth});
    }
    prev.addEventListener('click', () => move(-1));
    next.addEventListener('click', () => move(1));
    list.addEventListener('scroll', updateArrows, {passive:true});
    if ('ResizeObserver' in window) new ResizeObserver(updateArrows).observe(list);
    else window.addEventListener('resize', updateArrows);
    const selected = list.querySelector('[aria-current]');
    if (selected) {
      // Keep the last choice visible without moving the page away from the player.
      list.scrollTo({left: selected.getBoundingClientRect().left - list.firstElementChild.getBoundingClientRect().left, behavior:'instant'});
    }
    updateArrows();
  }

  // The archive and player share a long section. Jumping inside it may not cross
  // an intersection threshold, so track the section just below the sticky header.
  let currentSection;
  function updateNavigation() {
    const line = Math.max(125, Math.min(innerHeight * .3, 270));
    const active = sections.find(section => section.getBoundingClientRect().bottom > line);
    if (currentSection === active) return;
    currentSection = active;
    navLinks.forEach(link => {
      if (active && link.hash === '#' + active.id) link.setAttribute('aria-current', 'location');
      else link.removeAttribute('aria-current');
    });
  }
  window.addEventListener('scroll', updateNavigation, {passive:true});
  window.addEventListener('resize', updateNavigation);
  window.addEventListener('pageshow', updateNavigation);
  updateNavigation();

  if ('IntersectionObserver' in window) {
    const floatingShop = document.querySelector('.floating-shop');
    const visibleControls = new Set();
    const shopObserver = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) visibleControls.add(entry.target);
        else visibleControls.delete(entry.target);
      });
      floatingShop.hidden = visibleControls.size > 0;
    });
    document.querySelectorAll('.hero, .shop-options, .video-archive, .video-layout, .video-analysis').forEach(el => shopObserver.observe(el));
    // Keep the graph running while it is visible. A direct link may still be
    // scrolling to the player when the observer first reports its position.
    const visiblePlayback = new Set();
    const playbackObserver = new IntersectionObserver(entries => {
      const wasVisible = visiblePlayback.size > 0;
      for (const entry of entries) {
        if (entry.isIntersecting) visiblePlayback.add(entry.target);
        else visiblePlayback.delete(entry.target);
      }
      if (wasVisible && visiblePlayback.size === 0) video.pause();
    });
    document.querySelectorAll('.video-layout, .analysis-panel').forEach(el => playbackObserver.observe(el));
  }

  const syncPlay = () => { playButton.hidden = !video.paused && !video.ended; };
  const attemptPlay = async () => {
    videoError.hidden = true;
    try { await video.play(); } catch { syncPlay(); }
  };
  playButton.addEventListener('click', attemptPlay);
  ['play','pause','ended'].forEach(event => video.addEventListener(event, syncPlay));
  video.addEventListener('error', () => { videoError.hidden = false; playButton.hidden = true; });
  const source = video.querySelector('source');
  if (source) source.addEventListener('error', () => { videoError.hidden = false; });
  $('retry-video').addEventListener('click', () => { videoError.hidden = true; playButton.hidden = false; video.load(); attemptPlay(); });

  function drawChart() {
    if (!analysis || !analysis.frames.length) return;
    const frames = analysis.frames;
    const max = Math.max(...frames.map(frame => frame.motionPercent), 1) * 1.12;
    const color = activeMode === 'activity' ? '#568e73' : activeMode === 'pattern' ? '#c29b56' : '#728eac';
    graphPoints = frames.map(frame => frame.measured === false ? null : [4 + frame.t / analysis.duration * 312, 76 - frame.motionPercent / max * 70]);
    const segments = [];
    let segment = [];
    graphPoints.forEach(point => {
      if (point) segment.push(point);
      else if (segment.length) { segments.push(segment); segment = []; }
    });
    if (segment.length) segments.push(segment);
    const waves = segments.map(points => {
      const line = points.map(point => point.join(',')).join(' ');
      return `<polygon points="${points[0][0]},80 ${line} ${points[points.length - 1][0]},80" fill="${color}" opacity=".08"/><polyline points="${line}" fill="none" stroke="${color}" stroke-width="1.8" stroke-linejoin="round"/>`;
    }).join('');
    const averageY = 76 - analysis.summary.averageMotionPercent / max * 70;
    $('analysis-chart').innerHTML = `<svg viewBox="0 0 320 80" preserveAspectRatio="xMidYMid meet" aria-hidden="true"><path d="M0 25H320M0 55H320" fill="none" stroke="#edf0f3"/><line class="chart-average" x1="4" x2="316" y1="${averageY}" y2="${averageY}" stroke="#7e857e" stroke-width="1" stroke-dasharray="4 3"/>${waves}<line id="chart-cursor" x1="4" x2="4" y1="0" y2="80" stroke="${color}" stroke-width="1" opacity=".4"/><circle id="chart-point" cx="4" cy="76" r="3.5" fill="${color}"/></svg>`;
    $('analysis-chart').setAttribute('aria-label', '닭들이 많이 움직일 때 선이 올라가요. 점선은 영상 전체의 평균이에요.');
  }
  function updateFrame() {
    if (!analysis) return;
    const time = video.currentTime || 0;
    const index = Math.max(0, Math.min(analysis.frames.length - 1, Math.floor(time / analysis.sampleInterval)));
    const frame = analysis.frames[index];
    const measured = frame.measured !== false;
    text('current-time', clock(time));
    if (activeMode === 'density') {
      const maxZone = Math.max(...frame.zones, 0);
      [...$('zone-grid').children].forEach((cell, i) => {
        const intensity = measured && maxZone > 0 ? frame.zones[i] / maxZone : 0;
        cell.style.background = `hsl(${145 - intensity * 105} ${22 + intensity * 35}% ${96 - intensity * 25}%)`;
        cell.querySelector('strong').textContent = !measured ? '–' : intensity >= .67 ? '많음' : intensity >= .33 ? '중간' : '적음';
      });
    }
    if ($('chart-cursor')) {
      $('chart-cursor').style.display = graphPoints[index] ? '' : 'none';
      $('chart-point').style.display = graphPoints[index] ? '' : 'none';
    }
    if (graphPoints[index] && $('chart-cursor')) {
      const [x,y] = graphPoints[index];
      $('chart-cursor').setAttribute('x1',x); $('chart-cursor').setAttribute('x2',x);
      $('chart-point').setAttribute('cx',x); $('chart-point').setAttribute('cy',y);
    }
  }
  function renderMode() {
    const mode = modes[activeMode];
    $('video-caption-block').hidden = activeMode === 'farm';
    text('video-caption', mode.description || '');
    text('analysis-title', mode.analysis);
    text('chart-question', mode.question);
    const comparison = $('clip-comparison');
    comparison.hidden = analysisFailed || !comparison.textContent || activeMode === 'density' || activeMode === 'pattern';
    text('analysis-detail', mode.detail);
    $('video-panel').hidden = analysisFailed;
    if (analysisFailed) return;
    $('zone-grid').hidden = activeMode !== 'density';
    $('zone-legend').hidden = activeMode !== 'density';
    $('chart-block').hidden = activeMode === 'density';
    if (!analysis) { $('analysis-chart').textContent = '움직임 그래프를 불러오는 중이에요.'; return; }
    const duration = `${Math.round(analysis.duration)}초`;
    text('video-duration', `${duration} 영상`); text('chart-end', clock(Math.round(analysis.duration)));
    drawChart(); updateFrame();
  }
  $('zone-grid').innerHTML = zoneNames.map(name => `<div><span>${name}</span><strong>적음</strong></div>`).join('');
  async function selectMode(tab, autoplay = true) {
    const nextMode = tab.dataset.mode;
    if (nextMode === activeMode) { if (autoplay) attemptPlay(); return; }
    const token = ++mediaChange;
    const nearEnd = video.ended || (Number.isFinite(video.duration) && video.currentTime >= video.duration - .75);
    const seek = nearEnd ? 0 : (video.currentTime || 0);
    video.pause(); activeMode = nextMode; videoError.hidden = true;
    tabs.forEach(item => { const selected = item === tab; item.setAttribute('aria-selected', String(selected)); item.tabIndex = selected ? 0 : -1; });
    $('video-panel').setAttribute('aria-labelledby',tab.id);
    video.poster = media.posters[activeMode];
    video.src = media.videos[activeMode];
    video.setAttribute('aria-label',modes[activeMode].title + ' 영상');
    playButton.hidden = false;
    renderMode();
    const ready = () => {
      if (token !== mediaChange) return;
      if (Number.isFinite(video.duration)) video.currentTime = Math.min(seek, Math.max(0,video.duration - .2));
      if (autoplay) attemptPlay();
    };
    video.addEventListener('loadedmetadata',ready,{once:true});
    video.load();
  }
  tabs.forEach((tab,index) => {
    tab.addEventListener('click', () => selectMode(tab));
    tab.addEventListener('keydown',event => {
      if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
      event.preventDefault();
      const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
      tabs[next].focus(); selectMode(tabs[next]);
    });
  });
  video.addEventListener('timeupdate', updateFrame);
  video.addEventListener('seeked', updateFrame);
  function seekTo(seconds) {
    const seek = () => {
      video.currentTime = seconds;
      attemptPlay();
      updateFrame();
    };
    if (video.readyState >= 1) seek();
    else {
      video.addEventListener('loadedmetadata', seek, { once:true });
      video.load();
    }
    video.scrollIntoView({
      block:'center',
      behavior:matchMedia('(prefers-reduced-motion:reduce)').matches ? 'instant' : 'smooth'
    });
  }
  document.querySelectorAll('[data-seek]').forEach(button => {
    button.addEventListener('click', () => seekTo(Number(button.dataset.seek)));
  });
  $('video-peak').addEventListener('click', () => {
    const highlight = $('video-peak').dataset.highlight;
    if (highlight !== undefined) seekTo(Number(highlight));
    else if (analysis) seekTo(analysis.summary.peakTime);
  });

  async function loadAnalysis() {
    const response = await fetch(media.analysisUrl);
    if (!response.ok) throw new Error('analysis unavailable');
    const result = await response.json();
    if ((result.version && result.version !== media.version) ||
        (media.duration && Math.abs(result.duration - media.duration) > 0.1)) throw new Error('mismatched clip');
    if (!Array.isArray(result.frames) || !result.frames.length) throw new Error('no samples');
    analysis = result;
    if (result.frames.slice(1).some(frame => frame.measured === false)) {
      document.querySelector('.chart-average-key').textContent = '평균 움직임 · 닭이 잘 안 보일 때는 선이 잠깐 끊겨요.';
    }
    const chickenOnly = result.detection?.enabled === true;
    const { averageMotionPercent, peakMotionPercent, activeZoneLabel } = result.summary;
    if (averageMotionPercent > 0 && peakMotionPercent > 0) {
      const zone = friendlyZone(activeZoneLabel);
      if (chickenOnly && zoneNames.includes(zone) && document.querySelector('.video-insight[data-story="fallback"]')) {
        text('video-insight-title', `화면 ${zone}에서 닭들이 많이 움직였어요`);
        text('video-insight-description', '아래 버튼을 누르면 닭들이 가장 바빴던 순간부터 다시 볼 수 있어요.');
      }
      $('video-peak').hidden = false;
    }
    renderMode();
  }
  if (media.analysisUrl) {
    renderMode();
    loadAnalysis().catch(() => {
      analysis = null;
      analysisFailed = true;
      renderMode();
    });
  }

  // A direct link to an archived clip opens the same player and its own report.
  if (location.hash === '#farm-video' && !$('farm-video').querySelector('.latest-link').hidden) {
    attemptPlay();
  }

  let hiddenUntil = 0;
  try { hiddenUntil = Number(localStorage.getItem(noticeKey)) || 0; } catch { /* Show the notice without storage. */ }
  if (Date.now() >= hiddenUntil && !location.hash) {
    const scheduleNotice = () => {
      setTimeout(() => {
        if (!noticeOpened && !location.hash && window.scrollY < 50 && !dialogs.some(dialog => dialog.open)) showNotice();
      }, 1600);
    };
    const introAnimation = $('brand-intro').getAnimations?.()[0];
    if (introAnimation) introAnimation.finished.then(scheduleNotice, scheduleNotice);
    else scheduleNotice();
  }
})();
