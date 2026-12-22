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
    farm: { title:'농장 모습', analysis:'언제 가장 분주했을까요?', detail:'선이 높을수록 영상에 잡힌 닭들의 움직임이 많았어요.' },
    activity: { title:'움직임', caption:'움직이는 모습을 찾아봐요', description:'움직임이 보이는 부분에 초록색을 칠했어요.', analysis:'닭들이 얼마나 움직였을까요?', detail:'선이 높게 올라간 때를 영상에서 찾아봐요.' },
    density: { title:'움직인 곳', caption:'어디에서 많이 움직였을까요?', description:'움직임이 많은 곳은 노랗거나 빨갛게 보여요.', analysis:'이 장면에서 많이 움직인 곳', detail:'화면을 아홉 칸으로 나눴어요. 색이 진한 칸에서 움직임이 더 많이 보였어요.' },
    pattern: { title:'움직인 방향', caption:'닭들이 어디로 갔을까요?', description:'화살표를 따라 닭들이 어느 쪽으로 움직였는지 볼 수 있어요.', analysis:'움직임이 달라지는 모습', detail:'선을 보면 움직임이 늘거나 줄어든 때를 알 수 있어요.' }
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
      description: '식품을 만들고 포장하는 동안 안전을 해칠 수 있는 요소를 찾아 관리하는 기준이에요.',
      source: 'https://www.standard.go.kr/KSCI/crtfcSystem/searchCrtfcSystemView.do?crtfcstId=0000000470&crtfcstReformNo=0000&firstChk=ok&menuId=60373&topMenuId=536&upperMenuId=537&viewPage=system'
    },
    antibiotic: {
      description: '사료와 사육 관리가 무항생제축산물 기준에 맞는지 확인하는 인증이에요.',
      source: 'https://www.naqs.go.kr/hp/contents/contentsTab.do?menuId=MN20390'
    },
    sixth: {
      description: '농산물을 생산하면서 가공이나 판매, 체험 사업도 함께 운영하는 곳에 주는 인증이에요.',
      source: 'https://xn--980b99s59h34f6tl.com/home/biz/company.cs?act=view&idx=4504'
    },
    naepo: {
      description: '내포천애는 홍성군에서 함께 사용하는 농특산물 브랜드예요.',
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

  // Dates are Korean calendar days. The purchase date stays in the browser.
  const archive = $('past-videos');
  if (!archive.hidden) {
    const entries = [...$('archive-list').children];
    const past = entries.filter(item => !item.hasAttribute('data-current'));
    const picker = $('archive-date');
    const reset = $('archive-reset');
    const more = $('archive-more');
    const batch = 3;
    const selected = past.findIndex(item => item.querySelector('[aria-current]'));
    let limit = Math.max(batch, Math.ceil((selected + 1) / batch) * batch);
    const showArchive = () => {
      const date = picker.value;
      const match = date && picker.validity.valid && entries.find(item => item.dataset.posted <= date);
      const day = match && match.dataset.posted;
      const visible = date ? entries.filter(item => item.dataset.posted === day) : past.slice(0, limit);
      entries.forEach(item => { item.hidden = !visible.includes(item); });
      more.hidden = !!date || limit >= past.length;
      reset.hidden = !date;
      text('archive-date-label', date ? date.replaceAll('-', '. ') : '구매일로 찾기');
      let message = '달걀을 산 날짜를 고르면 그 무렵 영상이 나와요.';
      if (date > picker.max) message = '오늘까지의 날짜를 골라 주세요.';
      else if (date && !match) message = '첫 영상은 ' + past[past.length - 1].querySelector('time').textContent + '에 올렸어요.';
      else if (date) message = day === date ? '이날 올린 영상이에요.' : '그날 기준으로 가장 최근에 올린 영상이에요.';
      text('archive-message', message);
    };
    picker.parentElement.hidden = false;
    picker.addEventListener('click', event => {
      if (event.detail === 0) return;
      try { picker.showPicker?.(); } catch { /* Native date entry is still available. */ }
    });
    picker.addEventListener('change', showArchive);
    reset.addEventListener('click', () => {
      picker.value = '';
      showArchive();
      picker.focus({preventScroll:true});
    });
    more.addEventListener('click', () => {
      const next = past[limit];
      limit += batch;
      showArchive();
      next.querySelector('a').focus();
    });
    showArchive();

    window.addEventListener('pageshow', showArchive);
  }

  // All sections stay in document order; header links are optional shortcuts.
  if ('IntersectionObserver' in window) {
    const sectionObserver = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (!entry.isIntersecting) return;
        navLinks.forEach(link => {
          if (link.hash === '#' + entry.target.id) link.setAttribute('aria-current', 'location');
          else link.removeAttribute('aria-current');
        });
      });
    }, { rootMargin:'-18% 0px -55% 0px' });
    sections.forEach(section => sectionObserver.observe(section));
    const floatingShop = document.querySelector('.floating-shop');
    const visibleControls = new Set();
    const shopObserver = new IntersectionObserver(entries => {
      entries.forEach(entry => {
        if (entry.isIntersecting) visibleControls.add(entry.target);
        else visibleControls.delete(entry.target);
      });
      floatingShop.hidden = visibleControls.size > 0;
    });
    document.querySelectorAll('.shop-options, .video-archive, .video-layout').forEach(el => shopObserver.observe(el));
    const playbackObserver = new IntersectionObserver(entries => {
      if (!entries[0].isIntersecting) video.pause();
    }, { threshold:0 });
    playbackObserver.observe($('farm-video'));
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
    $('analysis-chart').setAttribute('aria-label', '영상 속 움직임 그래프. 선이 높을수록 움직임이 많은 때예요.');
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
    text('video-caption-title', mode.caption || '');
    text('video-caption', mode.description || '');
    text('analysis-title', mode.analysis);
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
    text('video-duration', `${duration} 영상`); text('chart-end', clock(Math.round(analysis.duration))); text('chart-title', '시간에 따른 움직임');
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
      document.querySelector('.chart-average-key').textContent = '점선은 영상 평균이에요. 닭이 잘 보이지 않는 구간은 비워 뒀어요.';
    }
    const chickenOnly = result.detection?.enabled === true;
    const { averageMotionPercent, peakMotionPercent, activeZoneLabel } = result.summary;
    if (averageMotionPercent > 0 && peakMotionPercent > 0) {
      const zone = friendlyZone(activeZoneLabel);
      if (chickenOnly && zoneNames.includes(zone) && document.querySelector('.video-insight[data-story="fallback"]')) {
        text('video-insight-title', `화면 ${zone}에서 닭들이 많이 움직였어요`);
        text('video-insight-description', '닭들이 어떻게 움직이는지 한 장면씩 살펴봤어요.');
      }
      const reason = $('video-insight-reason');
      if (reason.hidden && document.querySelector('.video-insight[data-story="fallback"]')) {
        reason.textContent = chickenOnly
          ? '인공지능이 앞뒤 장면을 비교해 닭들의 움직임이 잘 보이는 장면을 골랐어요.'
          : '앞뒤 장면을 비교해 움직임이 잘 보이는 장면을 골랐어요.';
        reason.hidden = false;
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
  if (location.hash === '#farm-video' && new URLSearchParams(location.search).get('video') === media.version) {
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
