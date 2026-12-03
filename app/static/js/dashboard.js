/* RansomGuard SAT Center Dashboard JS - Multi-Page Routing Version */
const API_BASE = '/api/v1';
const LS_KEY_INCLUDE_SIMULATION = 'rg_include_simulation';
let threatChart = null;
let currentTargetUserIdForDevice = null;

/* 추가/수정 겸용 모달 상태 (null이면 신규 추가, 값이 있으면 해당 id 수정 모드) */
let editingUserId = null;
let editingDeviceId = null;
let editingEquipmentId = null;
let editingCampaignId = null;
/* 수정 시 원본 조회용 로드 캐시 */
const _deviceCache = {};
let _equipmentCache = [];
let _campaignCache = [];

function getIncludeSimulationState() {
  return localStorage.getItem(LS_KEY_INCLUDE_SIMULATION) === 'true';
}

document.addEventListener('DOMContentLoaded', () => {
  const path = window.location.pathname;

  // 상단 헤더 시뮬레이션 토글 버튼 이벤트 연동 및 localStorage 동기화
  const simToggle = document.getElementById('includeSimulationToggle');
  if (simToggle) {
    simToggle.checked = getIncludeSimulationState();
    simToggle.addEventListener('change', (e) => {
      localStorage.setItem(LS_KEY_INCLUDE_SIMULATION, e.target.checked);
      if (window.location.pathname === '/' || window.location.pathname === '/dashboard') {
        loadOverviewStats();
        loadRecentEvents(false);
      } else if (window.location.pathname === '/campaigns/sent') {
        loadCampaignDispatches();
      } else if (window.location.pathname === '/wifi') {
        loadWifiEventLogs();
      } else if (window.location.pathname === '/nfc-card') {
        loadNfcTagEvents();
      } else if (window.location.pathname === '/nfc-logs') {
        loadNfcEventLogs();
      }
    });
  }

  // 페이지 경로별 초기 동적 데이터 1회 로드
  if (path === '/' || path === '/dashboard') {
    loadOverviewStats();
    loadRecentEvents(false);

    // SSE (Server-Sent Events) 기반 실시간 수집 이벤트 동기화
    try {
      const evtSource = new EventSource(`${API_BASE}/stats/stream`);
      evtSource.addEventListener('stats_update', () => {
        const currentPath = window.location.pathname;
        if (currentPath === '/' || currentPath === '/dashboard') {
          loadOverviewStats();
          // 전체 리로드 대신 새 이벤트만 맨 위에 추가 (로드된 과거 이력/스크롤 위치 보존)
          refreshNewerEvents(false);
        } else if (currentPath === '/nfc-card' || currentPath.startsWith('/nfc-card')) {
          loadNfcTagEvents();
        } else if (currentPath === '/nfc-logs' || currentPath.startsWith('/nfc-logs')) {
          loadNfcEventLogs();
        } else if (currentPath === '/simulator') {
          refreshNewerEvents(true);
        }
      });
    } catch (e) {
      console.warn('SSE EventSource setup failed:', e);
    }
  } else if (path === '/users') {
    loadUsersAndDevices();
  } else if (path === '/equipments') {
    loadTrainingEquipments();
  } else if (path === '/campaigns') {
    loadCampaigns();
  } else if (path === '/campaigns/sent') {
    loadCampaignDispatches();
  } else if (path === '/emails/preview' || path.startsWith('/emails/preview')) {
    updateEmailTemplatePreview();
  } else if (path === '/wifi' || path.startsWith('/wifi')) {
    loadWifiEventLogs();
  } else if (path === '/nfc-card' || path.startsWith('/nfc-card')) {
    initNfcCardManager();
  } else if (path === '/nfc-logs' || path.startsWith('/nfc-logs')) {
    loadNfcEventLogs();
  } else if (path === '/simulator' || path.startsWith('/simulator')) {
    loadRecentEvents(true);
  }

  // 모달 오버레이(배경) 클릭 시 닫기 전역 핸들러
  document.addEventListener('click', (e) => {
    if (e.target && e.target.classList && e.target.classList.contains('modal-overlay')) {
      e.target.classList.remove('open');
    }
  });
});

/* Helper: Realtime KPI Value Update with Visual Pulse Animation */
function updateKpiValue(elemId, newValue) {
  const el = document.getElementById(elemId);
  if (!el) return;
  const strVal = String(newValue);
  if (el.innerText !== strVal) {
    el.innerText = strVal;
    el.classList.remove('kpi-updated');
    void el.offsetWidth; // Trigger reflow for CSS animation restart
    el.classList.add('kpi-updated');
  }
}

/* Helper: 클립보드 복사 (버튼 아이콘 잠시 체크로 피드백) */
function copyText(text, btn) {
  const done = () => {
    if (!btn) return;
    const prev = btn.innerHTML;
    btn.innerHTML = '<i class="fa-solid fa-check" style="color:#10b981;"></i>';
    setTimeout(() => { btn.innerHTML = prev; }, 1200);
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(done).catch(() => fallbackCopy(text, done));
  } else {
    fallbackCopy(text, done);
  }
}
function fallbackCopy(text, cb) {
  try {
    const ta = document.createElement('textarea');
    ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
    document.body.appendChild(ta); ta.select();
    document.execCommand('copy');
    document.body.removeChild(ta);
    if (cb) cb();
  } catch (e) { console.error('copy failed', e); }
}
window.copyText = copyText;

/* 1. Overview KPI Stats & Chart */
async function loadOverviewStats() {
  try {
    const includeSim = getIncludeSimulationState();
    const res = await fetch(`${API_BASE}/stats/overview?include_simulation=${includeSim}`);
    if (!res.ok) return;
    const data = await res.json();

    updateKpiValue('kpi-total-users', data.total_users);
    updateKpiValue('kpi-total-devices', data.total_devices || 0);
    updateKpiValue('kpi-total-equipments', data.total_equipments || 0);
    updateKpiValue('kpi-total-events', data.total_events);

    // 통합 위험 행위 유형별 수치 & 비율(%) 렌더링
    renderDynamicThreatTypes(data.event_type_counts || {}, data.total_events || 0);
    renderThreatChart(data);
  } catch (err) {
    console.error('Failed to fetch overview stats:', err);
  }
}

function renderDynamicThreatTypes(countsMap, totalEvents) {
  const container = document.getElementById('dynamicThreatTypeList');
  if (!container) return;

  const typeConfig = {
    'email_open': { name: '이메일 오픈', icon: 'fa-envelope-open-text', badgeClass: 'badge-email_open', color: '#22d3ee' },
    'link_click': { name: '메일 내 링크 클릭', icon: 'fa-arrow-pointer', badgeClass: 'badge-link_click', color: '#fbbf24' },
    'qr_scan': { name: 'QR 코드 스캔', icon: 'fa-qrcode', badgeClass: 'badge-qr_scan', color: '#a78bfa' },
    'form_submit': { name: '로그인 폼 제출', icon: 'fa-key', badgeClass: 'badge-form_submit', color: '#f87171' },
    'ducky_beacon': { name: 'USB 러버더키 비콘', icon: 'fa-usb', badgeClass: 'badge-ducky_beacon', color: '#c084fc' },
    'usb_drop': { name: 'USB 드롭 열람', icon: 'fa-floppy-disk', badgeClass: 'badge-usb_drop', color: '#e879f9' },
    'wifi_connect': { name: '악성 Wi-Fi 접속', icon: 'fa-wifi', badgeClass: 'badge-wifi_connect', color: '#38bdf8' },
    'nfc_tag': { name: 'NFC 태그', icon: 'fa-rss', badgeClass: 'badge-nfc_tag', color: '#34d399' }
  };

  const allTypes = Array.from(new Set([...Object.keys(typeConfig), ...Object.keys(countsMap)]));

  if (allTypes.length === 0) {
    container.innerHTML = '<div style="color: var(--text-sub); font-size: 0.88rem;">수집된 위협 정보가 없습니다.</div>';
    return;
  }

  container.innerHTML = allTypes.map(typeKey => {
    const config = typeConfig[typeKey] || {
      name: typeKey.toUpperCase().replace('_', ' '),
      icon: 'fa-shield-cat',
      badgeClass: 'badge-email_open',
      color: '#22d3ee'
    };
    const count = countsMap[typeKey] || 0;
    const percent = totalEvents > 0 ? ((count / totalEvents) * 100).toFixed(1) : 0;

    return `
      <div style="background: rgba(255, 255, 255, 0.03); border: 1px solid var(--border-color); border-left: 4px solid ${config.color}; border-radius: 8px; padding: 0.75rem 0.9rem; display: flex; align-items: center; justify-content: space-between;">
        <div style="display: flex; align-items: center; gap: 0.6rem;">
          <i class="fa-solid ${config.icon}" style="color: ${config.color}; font-size: 1rem;"></i>
          <div>
            <div style="font-weight: 600; font-size: 0.88rem; color: #fff;">${config.name}</div>
            <div style="font-size: 0.75rem; color: var(--text-sub);">유형: ${typeKey}</div>
          </div>
        </div>
        <div style="text-align: right;">
          <span style="font-family: 'Plus Jakarta Sans', sans-serif; font-size: 1.15rem; font-weight: 800; color: #fff;">${count}</span>
          <span style="font-size: 0.75rem; color: var(--text-muted); margin-left: 4px;">건 (${percent}%)</span>
        </div>
      </div>
    `;
  }).join('');
}

function renderThreatChart(stats) {
  const ctx = document.getElementById('threatDistributionChart');
  if (!ctx) return;

  const newData = [
    stats.email_open_count,
    stats.link_click_count,
    stats.form_submit_count,
    stats.ducky_beacon_count,
    stats.usb_drop_count || 0,
    stats.wifi_connect_count || 0,
    stats.nfc_tag_count || 0
  ];

  if (threatChart) {
    threatChart.data.datasets[0].data = newData;
    threatChart.update('none');
  } else {
    threatChart = new Chart(ctx, {
      type: 'doughnut',
      data: {
        labels: ['이메일 개봉 (Pixel)', '링크 클릭 (Click)', '폼 제출 (Form)', 'USB 러버더키 (Beacon)', 'USB 드롭 (열람)', '악성 Wi-Fi 접속', 'NFC 태그 (Tag)'],
        datasets: [{
          data: newData,
          backgroundColor: ['#22d3ee', '#fbbf24', '#f87171', '#c084fc', '#e879f9', '#38bdf8', '#34d399'],
          borderWidth: 0
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: {
          duration: 750 // 최초 생성 시만 애니메이션 적용
        },
        plugins: {
          legend: {
            position: 'bottom',
            labels: { color: '#94a3b8', font: { family: 'Inter', size: 12 } }
          }
        },
        cutout: '70%'
      }
    });
  }
}

/* 2. Recent Events Timeline (Separated for Simulation) */
/* 최근 감지 이벤트 피드: 최신순 표시 + 아래로 스크롤 시 과거 이력을 커서(before_id)로 더 로드 */
const EVENT_FEED_PAGE = 20;
const _eventFeedState = {
  eventFeedList: { isSim: false, minId: null, maxId: null, loading: false, done: false, bound: false },
  simEventFeedList: { isSim: true, minId: null, maxId: null, loading: false, done: false, bound: false },
};

function _eventsFeedUrl(isSim, extra = '') {
  let url = `${API_BASE}/stats/events?limit=${EVENT_FEED_PAGE}`;
  if (isSim) url += `&is_simulation=true`;
  else url += `&include_simulation=${getIncludeSimulationState()}`;
  return url + extra;
}

function _eventItemHTML(evt) {
  const _d = new Date(evt.timestamp);
  const _p = (n) => String(n).padStart(2, '0');
  const timeStr = `${_d.getFullYear()}-${_p(_d.getMonth() + 1)}-${_p(_d.getDate())} ${_p(_d.getHours())}:${_p(_d.getMinutes())}:${_p(_d.getSeconds())}`;
  const details = evt.payload_details || {};
  const isUnregistered = details.user_status === 'unregistered' || (!evt.user_id && (details.raw_email || details.user_email || details.mac_or_serial));
  const macVal = details.mac_or_serial || details.mac_address || '';

  let userTagStr = '';
  if (details.user_name) userTagStr = `[${details.user_name}]`;
  else if (details.user_email) userTagStr = `[${details.user_email}]`;
  else if (macVal) userTagStr = `[MAC: ${macVal}]`;
  if (details.hostname) userTagStr += ` (PC: ${details.hostname})`;
  if (evt.event_type === 'wifi_connect' && details.ssid) userTagStr += ` (SSID: ${details.ssid})`;

  // 유입 경로 태그 판별 (진짜 이메일 유입과 NFC, QR, Wi-Fi 명확히 구별)
  if (details.via_nfc || evt.event_type === 'nfc_tag' || details.nfc_token) {
    userTagStr += ` [NFC유입]`;
  } else if (details.via_qr) {
    userTagStr += ` [QR유입]`;
  } else if (details.via_wifi || evt.event_type === 'wifi_connect' || details.ssid) {
    userTagStr += ` [Wi-Fi유입]`;
  } else if (details.via_email || (details.email_token && (details.detection_method === 'email_landing' || details.detection_method === 'email_token_dispatch_tracking' || details.campaign_id))) {
    userTagStr += ` [이메일유입]`;
  }

  const simTag = evt.is_simulation ? `<span class="badge" style="background: rgba(148, 163, 184, 0.2); color: #cbd5e1; border: 1px solid #475569; margin-right: 4px;">TEST SIM</span>` : '';
  const unregTag = isUnregistered ? `<span class="badge" style="background: rgba(239, 68, 68, 0.2); color: #f87171; border: 1px solid #ef4444; margin-right: 4px;">미등록 시도</span>` : '';

  const isWifi = evt.event_type === 'wifi_connect';
  const isForm = evt.event_type === 'form_submit';
  const isNfc = evt.event_type === 'nfc_tag';
  let itemClickAttr = '';
  let detailBadge = '';
  if (isWifi) {
    itemClickAttr = `style="cursor: pointer;" title="클릭하여 Wi-Fi Pro 상세 패킷·DNS·세션 로그 조회" onclick="openWifiProModalFromEvent(${Number(evt.id) || 0}, ${evt.user_id != null ? Number(evt.user_id) : 'null'}, '${_evtEsc(macVal)}', '${_evtEsc(details.ssid || '')}', '${_evtEsc(details.bssid || '')}', '${_evtEsc(details.user_name || details.user_email || '')}')"`;
    detailBadge = `<span style="margin-left: 0.45rem; font-size: 0.7rem; padding: 1px 6px; border-radius: 999px; background: rgba(56, 189, 248, 0.14); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.35);"><i class="fa-solid fa-satellite-dish"></i> 상세 로그</span>`;
  } else if (isForm) {
    itemClickAttr = `style="cursor: pointer;" title="클릭하여 폼 제출 상세 입력 데이터(이메일/패스워드) 조회" onclick="openFormSubmitModalFromEvent(${Number(evt.id) || 0}, '${_evtEsc(evt.token || '')}', ${evt.user_id != null ? Number(evt.user_id) : 'null'}, '${_evtEsc(details.user_name || details.user_email || '')}')"`;
    detailBadge = `<span style="margin-left: 0.45rem; font-size: 0.7rem; padding: 1px 6px; border-radius: 999px; background: rgba(248, 113, 113, 0.14); color: #f87171; border: 1px solid rgba(248, 113, 113, 0.35);"><i class="fa-solid fa-key"></i> 입력 데이터</span>`;
  } else if (isNfc) {
    _nfcEventCache[evt.id] = evt;
    itemClickAttr = `style="cursor: pointer;" title="클릭하여 NFC 태깅 상세 RAW 데이터 조회" onclick="openNfcRawModal(${Number(evt.id) || 0})"`;
    detailBadge = `<span style="margin-left: 0.45rem; font-size: 0.7rem; padding: 1px 6px; border-radius: 999px; background: rgba(52, 211, 153, 0.14); color: #34d399; border: 1px solid rgba(52, 211, 153, 0.35);"><i class="fa-solid fa-code"></i> RAW 데이터</span>`;
  }

  return `
    <div class="event-item" ${itemClickAttr}>
      <div>
        ${simTag}
        ${unregTag}
        <span class="badge badge-${evt.event_type}">${evt.event_type}</span>
        <span style="margin-left: 0.5rem; color: var(--text-main); font-weight: 500;">${evt.ip_address}</span>
        <span style="margin-left: 0.5rem; color: var(--text-sub); font-size: 0.78rem;">${userTagStr}</span>
        ${detailBadge}
      </div>
      <div style="color: var(--text-sub); font-size: 0.78rem; white-space: nowrap;">${timeStr}</div>
    </div>
  `;
}

function _bindEventFeedScroll(feedId) {
  const st = _eventFeedState[feedId];
  if (st.bound) return;
  const feedEl = document.getElementById(feedId);
  if (!feedEl) return;
  feedEl.addEventListener('scroll', () => {
    // 아래로 스크롤해 끝 근처에 도달하면 과거 이력 추가 로드
    if (feedEl.scrollTop + feedEl.clientHeight >= feedEl.scrollHeight - 60) {
      loadOlderEvents(feedId);
    }
  });
  st.bound = true;
}

// 초기/리셋 로드 (최신 EVENT_FEED_PAGE건). 필터 변경 시에도 호출.
async function loadRecentEvents(isSim = false) {
  const feedId = isSim ? 'simEventFeedList' : 'eventFeedList';
  const feedEl = document.getElementById(feedId);
  if (!feedEl) return;
  const st = _eventFeedState[feedId];
  st.isSim = isSim; st.loading = true; st.done = false; st.minId = null; st.maxId = null;
  try {
    const res = await fetch(_eventsFeedUrl(isSim));
    if (!res.ok) { st.loading = false; return; }
    const events = await res.json();
    if (events.length === 0) {
      feedEl.innerHTML = `<div style="color: var(--text-sub); text-align: center; padding: 2rem;">수집된 ${isSim ? '시뮬레이션 모의' : '실제 훈련'} 위협 이벤트가 없습니다.</div>`;
      st.done = true; st.loading = false; return;
    }
    feedEl.innerHTML = events.map(_eventItemHTML).join('');
    st.maxId = events[0].id;
    st.minId = events[events.length - 1].id;
    st.done = events.length < EVENT_FEED_PAGE;
    _bindEventFeedScroll(feedId);
  } catch (err) {
    console.error('Failed to load events:', err);
  }
  st.loading = false;
}

// 과거 이력 추가 로드 (before_id 커서, 맨 아래에 append)
async function loadOlderEvents(feedId) {
  const st = _eventFeedState[feedId];
  const feedEl = document.getElementById(feedId);
  if (!feedEl || st.loading || st.done || st.minId == null) return;
  st.loading = true;
  try {
    const res = await fetch(_eventsFeedUrl(st.isSim, `&before_id=${st.minId}`));
    if (res.ok) {
      const events = await res.json();
      if (events.length) {
        feedEl.insertAdjacentHTML('beforeend', events.map(_eventItemHTML).join(''));
        st.minId = events[events.length - 1].id;
      }
      if (events.length < EVENT_FEED_PAGE) st.done = true;
    }
  } catch (err) {
    console.error('Failed to load older events:', err);
  }
  st.loading = false;
}

// SSE 수신 시: 이미 보여준 최신 id보다 새로운 이벤트만 맨 위에 prepend (로드된 과거 이력 보존)
async function refreshNewerEvents(isSim = false) {
  const feedId = isSim ? 'simEventFeedList' : 'eventFeedList';
  const feedEl = document.getElementById(feedId);
  if (!feedEl) return;
  const st = _eventFeedState[feedId];
  if (st.maxId == null) { await loadRecentEvents(isSim); return; }
  try {
    const res = await fetch(_eventsFeedUrl(isSim));
    if (!res.ok) return;
    const events = await res.json();
    const fresh = events.filter(e => e.id > st.maxId);  // 최신순(desc)
    if (fresh.length) {
      const atTop = feedEl.scrollTop < 40;
      feedEl.insertAdjacentHTML('afterbegin', fresh.map(_eventItemHTML).join(''));
      st.maxId = fresh[0].id;
      if (atTop) feedEl.scrollTop = 0;  // 맨 위를 보고 있었다면 새 이벤트가 보이도록 유지
    }
  } catch (err) {
    console.error('Failed to refresh events:', err);
  }
}

async function seedUsers() {
  if (!confirm('샘플 임직원 10명, 부서, 개인기기 및 최상위 훈련 전용 장비 초기 시드 데이터를 생성하시겠습니까?')) return;
  try {
    const res = await fetch(`${API_BASE}/users/seed`, { method: 'POST' });
    if (res.ok) {
      alert('초기 시드 데이터가 성공적으로 생성되었습니다!');
      window.location.reload();
    } else {
      alert('시드 데이터 생성 실패');
    }
  } catch (err) {
    console.error('Failed to seed users:', err);
    alert('시드 생성 중 네트워크 오류가 발생했습니다.');
  }
}
window.seedUsers = seedUsers;

/* 3. Users & Personal Devices */
async function loadUsersAndDevices() {
  try {
    const res = await fetch(`${API_BASE}/users/`);
    if (!res.ok) return;
    const users = await res.json();

    const container = document.getElementById('usersGridContainer');
    if (!container) return;

    if (users.length === 0) {
      container.innerHTML = '<div style="color: var(--text-sub); text-align: center; grid-column: 1/-1; padding: 3rem;">등록된 사용자가 없습니다. 상단 헤더의 "시드 데이터 삽입" 또는 "신규 사용자 추가" 버튼을 사용해 주세요.</div>';
      return;
    }

    // Fetch details with devices for each user
    const userCards = await Promise.all(users.map(async (u) => {
      const detailRes = await fetch(`${API_BASE}/users/${u.id}`);
      const detail = detailRes.ok ? await detailRes.json() : { devices: [] };
      return renderUserCard(u, detail.devices || []);
    }));

    container.innerHTML = userCards.join('');
  } catch (err) {
    console.error('Failed to load users:', err);
  }
}

function renderUserCard(user, devices) {
  const deviceChips = devices.map(d => {
    _deviceCache[d.id] = d;
    let icon = 'fa-desktop';
    if (d.device_type === 'mobile') icon = 'fa-mobile-screen-button';
    if (d.device_type === 'laptop') icon = 'fa-laptop';
    if (d.device_type === 'tablet') icon = 'fa-tablet-screen-button';

    let netInfo = [];
    if (d.ipv4_address) netInfo.push(`IPv4: ${d.ipv4_address}`);
    if (d.ipv6_address) netInfo.push(`IPv6: ${d.ipv6_address}`);
    if (d.mac_address) netInfo.push(`MAC: ${d.mac_address}`);
    if (d.serial_number) netInfo.push(`S/N: ${d.serial_number}`);
    const netInfoStr = netInfo.length > 0 ? ` (${netInfo.join(' | ')})` : '';

    return `
      <div class="device-chip" title="${d.device_name}${netInfoStr}">
        <i class="fa-solid ${icon}"></i> ${d.device_name}
        <span style="font-size:0.7rem; color:var(--secondary); margin-left:4px;">${netInfoStr}</span>
        <i class="fa-solid fa-pen" style="cursor:pointer; margin-left:4px; color: var(--secondary);" title="기기 정보 수정" onclick="openEditDeviceModal(${d.id})"></i>
        <i class="fa-solid fa-xmark" style="cursor:pointer; margin-left:4px; color: var(--danger);" onclick="deleteDevice(${d.id})"></i>
      </div>
    `;
  }).join('');

  const score = (user.security_score ?? 0);
  // 0 = 중립(이벤트 없음). 부호가 위험/우수 성향. 4단계: 초록(안전/우수) > 노랑(경미) > 주황(주의) > 빨강(심각)
  //  초록 ≥0 · 노랑 -20~-1(개봉) · 주황 -45~-21(클릭/스캔/wifi/USB) · 빨강 ≤-46(자격증명 제출·복합)
  const scoreColor = (
    score >= 0 ? '#10b981' :
    score >= -20 ? '#fbbf24' :
    score >= -45 ? '#f97316' :
    '#f87171'
  );
  const _uname = (user.name || '').replace(/'/g, "\\'");
  const scoreBadge = `
    <div title="클릭: 점수에 반영된 이벤트 보기" onclick="openEventLogModal('점수 관련 이벤트', {user_id: ${user.id}}, '${_uname} · 보안점수 ${score}')" style="cursor:pointer; display:flex; flex-direction:column; align-items:center; min-width:52px; padding:4px 8px; border-radius:10px; background:rgba(148,163,184,0.12); border:1px solid ${scoreColor};">
      <span style="font-size:1.1rem; font-weight:800; color:${scoreColor}; line-height:1;">${score}</span>
      <span style="font-size:0.6rem; color:var(--text-sub);">보안점수</span>
    </div>`;

  return `
    <div class="user-card">
      <div style="display:grid; grid-template-columns: 1fr 1fr; gap:0.4rem; margin-bottom:0.75rem;">
        <button class="btn btn-secondary btn-sm" onclick="openEditUserModal(${user.id})" title="사용자 정보 수정">
          <i class="fa-solid fa-pen" style="color:var(--secondary);"></i> 편집
        </button>
        <button class="btn btn-secondary btn-sm" onclick="deleteUser(${user.id})" title="사용자 삭제">
          <i class="fa-solid fa-trash" style="color:var(--danger);"></i> 삭제
        </button>
        <button class="btn btn-secondary btn-sm" onclick="resetUserPassword(${user.id}, '${(user.name || '').replace(/'/g, "\\'")}')" title="비밀번호 초기화 (새 임시 비밀번호 발급)">
          <i class="fa-solid fa-key" style="color:var(--primary);"></i> 비밀번호 초기화
        </button>
        <button class="btn btn-secondary btn-sm" onclick="setUserPassword(${user.id}, '${(user.name || '').replace(/'/g, "\\'")}')" title="비밀번호 직접 설정 (임시 비번 해제, 최초 로그인 변경 불필요)">
          <i class="fa-solid fa-lock" style="color:var(--secondary);"></i> 비밀번호 설정
        </button>
      </div>

      <div class="user-header">
        <div class="user-avatar">${user.name.charAt(0)}</div>
        <div style="flex:1; min-width:0;">
          <div style="font-weight:700; color:#fff; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${user.name} <span style="font-size:0.78rem; color:var(--text-sub); font-weight:normal;">(${user.position || '직원'})</span></div>
          <div style="font-size:0.8rem; color:var(--text-muted); white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">${user.email}</div>
        </div>
        ${scoreBadge}
      </div>

      ${user.temp_password ? `
      <div style="display:flex; align-items:center; gap:0.4rem; margin-bottom:0.6rem; padding:6px 10px; border:1px dashed var(--border-color); border-radius:8px; background:rgba(99,102,241,0.08);">
        <span style="font-size:0.72rem; color:var(--text-sub); white-space:nowrap;"><i class="fa-solid fa-key" style="color:var(--primary);"></i> 임시 비번</span>
        <code style="flex:1; font-size:0.78rem; color:#fff; word-break:break-all;">${user.temp_password}</code>
        <button class="btn btn-secondary btn-sm" title="임시 비밀번호 복사" onclick="copyText('${user.temp_password}', this)"><i class="fa-solid fa-copy"></i></button>
      </div>` : ''}

      <div style="font-size:0.8rem; color:var(--text-sub); margin-bottom:0.5rem; display:flex; justify-content:space-between; align-items:center;">
        <span>개인/업무용 기기 (${devices.length}개)</span>
        <button class="btn btn-secondary btn-sm" onclick="openAddDeviceModal(${user.id}, '${user.name}')">
          <i class="fa-solid fa-plus"></i> 기기 연결
        </button>
      </div>

      <div class="device-chip-list">
        ${deviceChips || '<span style="font-size:0.75rem; color:var(--text-sub);">등록된 기기 없음</span>'}
      </div>
    </div>
  `;
}

/* 4. Training Equipments (Top-Level Shared) */
async function loadTrainingEquipments() {
  try {
    const res = await fetch(`${API_BASE}/equipments/`);
    if (!res.ok) return;
    const equipments = await res.json();
    _equipmentCache = equipments;

    const container = document.getElementById('equipmentsGridContainer');
    if (!container) return;

    const emailEquipmentSelect = document.getElementById('sendEmailEquipmentSelect');
    if (emailEquipmentSelect && equipments.length > 0) {
      emailEquipmentSelect.innerHTML = equipments.map(eq => 
        `<option value="${eq.device_token}">${eq.equipment_name} (${eq.device_token.substring(0, 10)}...)</option>`
      ).join('');
    }

    if (equipments.length === 0) {
      container.innerHTML = '<div style="color: var(--text-sub); text-align: center; grid-column: 1/-1; padding: 3rem;">등록된 훈련용 전용 장비가 없습니다. "훈련 장비 등록" 버튼을 눌러 추가해 주세요.</div>';
      return;
    }

    container.innerHTML = equipments.map(eq => {
      let icon = 'fa-usb';
      if (eq.equipment_type === 'wifi_pineapple') icon = 'fa-wifi';
      else if (eq.equipment_type === 'usb_drop') icon = 'fa-hard-drive';

      const creatorText = eq.created_by_user_id ? `등록자 User ID: ${eq.created_by_user_id}` : '시스템 등록';

      return `
        <div class="user-card" style="border-top: 4px solid var(--primary);">
          <div style="display:flex; justify-content:flex-end; gap:0.4rem; margin-bottom:0.75rem;">
            <button class="btn btn-secondary btn-sm" onclick="openEventLogModal('장비 이벤트', {equipment_id: ${eq.id}}, '${(eq.equipment_name || '').replace(/'/g, "\\'")}')" title="이 장비의 관련 이벤트 로그 보기">
              <i class="fa-solid fa-list-ul" style="color:var(--primary);"></i> 이벤트
            </button>
            <button class="btn btn-secondary btn-sm" onclick="openEditEquipmentModal(${eq.id})" title="장비 정보 수정">
              <i class="fa-solid fa-pen" style="color:var(--secondary);"></i> 편집
            </button>
            <button class="btn btn-secondary btn-sm" onclick="deleteEquipment(${eq.id})" title="장비 삭제">
              <i class="fa-solid fa-trash" style="color:var(--danger);"></i> 삭제
            </button>
          </div>

          <div class="user-header">
            <div class="user-avatar" style="background: linear-gradient(135deg, var(--secondary), var(--primary));">
              <i class="fa-solid ${icon}"></i>
            </div>
            <div style="flex:1;">
              <div style="font-weight:700; color:#fff;">${eq.equipment_name}</div>
              <div style="font-size:0.8rem; color:var(--text-muted);">${eq.equipment_type} | Serial: ${eq.serial_number || 'N/A'}</div>
            </div>
          </div>

          <div style="font-size:0.8rem; color:var(--text-muted); margin-bottom:0.4rem;">
            ${eq.description || '설명 없음'}
          </div>

          <div style="font-size:0.75rem; color:var(--text-sub); border-top:1px solid var(--border-color); padding-top:0.5rem;">
            <div><i class="fa-solid fa-user-pen"></i> ${creatorText}</div>
            <div style="margin-top:0.5rem; display:flex; align-items:center; gap:0.4rem;">
              <span style="white-space:nowrap;">장비 토큰</span>
              <code style="flex:1; font-size:0.72rem; color:var(--secondary); background:rgba(255,255,255,0.05); padding:2px 6px; border-radius:6px; word-break:break-all;">${eq.device_token}</code>
              <button class="btn btn-secondary btn-sm" title="토큰 복사" onclick="copyText('${eq.device_token}', this)"><i class="fa-solid fa-copy"></i></button>
            </div>
          </div>
        </div>
      `;
    }).join('');
  } catch (err) {
    console.error('Failed to load equipments:', err);
  }
}

/* Modals & Forms */
function openAddUserModal() {
  editingUserId = null;
  document.getElementById('addUserForm').reset();
  document.getElementById('userModalTitle').innerText = '신규 사용자(직원) 등록';
  document.getElementById('userModalSubmitBtn').innerText = '등록하기';
  document.getElementById('addUserModal').classList.add('open');
}

async function openEditUserModal(userId) {
  editingUserId = userId;
  try {
    const res = await fetch(`${API_BASE}/users/${userId}`);
    if (!res.ok) { alert('사용자 정보를 불러오지 못했습니다.'); return; }
    const u = await res.json();
    document.getElementById('userNameInput').value = u.name || '';
    document.getElementById('userEmailInput').value = u.email || '';
    document.getElementById('userPositionInput').value = u.position || '';
    const dept = (window.DEPARTMENTS || []).find(d => d.id === u.department_id);
    document.getElementById('userDeptInput').value = dept ? dept.name : '';
    document.getElementById('userIsAdminInput').checked = !!u.is_admin;
    document.getElementById('userModalTitle').innerText = '사용자 정보 수정';
    document.getElementById('userModalSubmitBtn').innerText = '수정 저장';
    document.getElementById('addUserModal').classList.add('open');
  } catch (err) {
    console.error(err);
  }
}

function closeAddUserModal() {
  editingUserId = null;
  document.getElementById('addUserModal').classList.remove('open');
}

async function handleAddUserSubmit(e) {
  e.preventDefault();
  const name = document.getElementById('userNameInput').value;
  let email = document.getElementById('userEmailInput').value.trim();
  const position = document.getElementById('userPositionInput').value;
  const department_name = document.getElementById('userDeptInput').value;
  const adminEl = document.getElementById('userIsAdminInput');
  const is_admin = adminEl ? adminEl.checked : false;

  const isEdit = editingUserId !== null;

  // 이메일 도메인(@...)이 생략된 경우: 기본 도메인을 붙여 등록할지 한 번 더 확인
  if (!isEdit && email && !email.includes('@')) {
    const domain = window.EMAIL_DOMAIN || '';
    if (!domain) {
      alert('이메일 도메인(@...)을 입력해 주세요.');
      return;
    }
    if (!confirm(`도메인이 생략되었습니다.\n"${email}@${domain}" 으로 등록할까요?`)) {
      return;
    }
    email = `${email}@${domain}`;
  }
  const url = isEdit ? `${API_BASE}/users/${editingUserId}` : `${API_BASE}/users/`;
  const method = isEdit ? 'PATCH' : 'POST';

  try {
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, email, position, department_name, is_admin })
    });

    if (res.ok) {
      closeAddUserModal();
      document.getElementById('addUserForm').reset();
      // 신규 생성 시 임시 비밀번호는 사용자 카드에 표시됩니다(변경 전까지 복사 가능).
      window.location.reload();
    } else {
      alert(isEdit ? '사용자 정보 수정에 실패하였습니다.' : '사용자 등록에 실패하였습니다.');
    }
  } catch (err) {
    console.error(err);
  }
}

function openAddDeviceModal(userId, userName) {
  editingDeviceId = null;
  currentTargetUserIdForDevice = userId;
  document.getElementById('addDeviceForm').reset();
  document.getElementById('deviceModalTitle').innerHTML = `<span id="targetUserNameSpan">${userName}</span> 님에게 개인 기기 연결`;
  document.getElementById('deviceModalSubmitBtn').innerText = '기기 연결 등록';
  document.getElementById('addDeviceModal').classList.add('open');
}

function openEditDeviceModal(deviceId) {
  const d = _deviceCache[deviceId];
  if (!d) { alert('기기 정보를 찾을 수 없습니다. 목록을 새로고침해 주세요.'); return; }
  editingDeviceId = deviceId;
  currentTargetUserIdForDevice = d.user_id;
  document.getElementById('deviceNameInput').value = d.device_name || '';
  document.getElementById('deviceTypeSelect').value = d.device_type || 'pc';
  document.getElementById('deviceOsInput').value = d.os_info || '';
  document.getElementById('deviceMacAddressInput').value = d.mac_address || '';
  document.getElementById('deviceSerialNumberInput').value = d.serial_number || '';
  document.getElementById('deviceIpv4Input').value = d.ipv4_address || '';
  document.getElementById('deviceIpv6Input').value = d.ipv6_address || '';
  document.getElementById('deviceModalTitle').innerText = '기기 정보 수정';
  document.getElementById('deviceModalSubmitBtn').innerText = '수정 저장';
  document.getElementById('addDeviceModal').classList.add('open');
}

function closeAddDeviceModal() {
  editingDeviceId = null;
  document.getElementById('addDeviceModal').classList.remove('open');
}

async function handleAddDeviceSubmit(e) {
  e.preventDefault();
  const isEdit = editingDeviceId !== null;
  if (!isEdit && !currentTargetUserIdForDevice) return;

  const device_name = document.getElementById('deviceNameInput').value;
  const device_type = document.getElementById('deviceTypeSelect').value;
  const os_info = document.getElementById('deviceOsInput').value;
  const mac_address = document.getElementById('deviceMacAddressInput') ? document.getElementById('deviceMacAddressInput').value.trim() : '';
  const serial_number = document.getElementById('deviceSerialNumberInput') ? document.getElementById('deviceSerialNumberInput').value.trim() : '';
  const ipv4_address = document.getElementById('deviceIpv4Input') ? document.getElementById('deviceIpv4Input').value.trim() : '';
  const ipv6_address = document.getElementById('deviceIpv6Input') ? document.getElementById('deviceIpv6Input').value.trim() : '';

  const url = isEdit
    ? `${API_BASE}/devices/${editingDeviceId}`
    : `${API_BASE}/users/${currentTargetUserIdForDevice}/devices`;
  const method = isEdit ? 'PATCH' : 'POST';

  try {
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        device_name,
        device_type,
        os_info,
        mac_address: mac_address || null,
        serial_number: serial_number || null,
        ipv4_address: ipv4_address || null,
        ipv6_address: ipv6_address || null
      })
    });

    if (res.ok) {
      closeAddDeviceModal();
      document.getElementById('addDeviceForm').reset();
      loadUsersAndDevices();
    } else {
      alert(isEdit ? '기기 정보 수정에 실패하였습니다.' : '기기 등록에 실패하였습니다.');
    }
  } catch (err) {
    console.error(err);
  }
}

function openAddEquipmentModal() {
  editingEquipmentId = null;
  document.getElementById('addEquipmentForm').reset();
  document.getElementById('equipmentModalTitle').innerText = '최상위 훈련 전용 장비 등록';
  document.getElementById('equipmentModalSubmitBtn').innerText = '훈련 장비 등록';
  // 장비 토큰은 등록 완료 후 생성되므로 추가 모드에서는 숨김
  const tokenGroup = document.getElementById('eqTokenGroup');
  if (tokenGroup) tokenGroup.style.display = 'none';
  document.getElementById('addEquipmentModal').classList.add('open');
}

function openEditEquipmentModal(equipmentId) {
  const eq = _equipmentCache.find(x => x.id === equipmentId);
  if (!eq) { alert('장비 정보를 찾을 수 없습니다. 목록을 새로고침해 주세요.'); return; }
  editingEquipmentId = equipmentId;
  document.getElementById('eqNameInput').value = eq.equipment_name || '';
  document.getElementById('eqTypeSelect').value = eq.equipment_type || 'rubber_ducky';
  document.getElementById('eqSerialInput').value = eq.serial_number || '';
  document.getElementById('eqDescInput').value = eq.description || '';
  document.getElementById('eqCreatorSelect').value = eq.created_by_user_id ? String(eq.created_by_user_id) : '';
  // 시스템 자동 생성 장비 토큰을 읽기 전용으로 노출
  const tokenGroup = document.getElementById('eqTokenGroup');
  const tokenDisplay = document.getElementById('eqTokenDisplay');
  if (tokenGroup && tokenDisplay) {
    tokenDisplay.value = eq.device_token || '';
    tokenGroup.style.display = eq.device_token ? 'block' : 'none';
  }
  document.getElementById('equipmentModalTitle').innerText = '훈련 장비 정보 수정';
  document.getElementById('equipmentModalSubmitBtn').innerText = '수정 저장';
  document.getElementById('addEquipmentModal').classList.add('open');
}

function closeAddEquipmentModal() {
  editingEquipmentId = null;
  document.getElementById('addEquipmentModal').classList.remove('open');
}

async function handleAddEquipmentSubmit(e) {
  e.preventDefault();
  const equipment_name = document.getElementById('eqNameInput').value;
  const equipment_type = document.getElementById('eqTypeSelect').value;
  const serial_number = document.getElementById('eqSerialInput').value;
  const description = document.getElementById('eqDescInput').value;
  const creatorVal = document.getElementById('eqCreatorSelect').value;
  const created_by_user_id = creatorVal ? parseInt(creatorVal) : null;

  const isEdit = editingEquipmentId !== null;
  const url = isEdit ? `${API_BASE}/equipments/${editingEquipmentId}` : `${API_BASE}/equipments/`;
  const method = isEdit ? 'PATCH' : 'POST';

  try {
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ equipment_name, equipment_type, serial_number, description, created_by_user_id })
    });

    if (res.ok) {
      closeAddEquipmentModal();
      document.getElementById('addEquipmentForm').reset();
      loadTrainingEquipments();
    } else {
      alert(isEdit ? '훈련 장비 정보 수정에 실패하였습니다.' : '훈련 장비 등록에 실패하였습니다.');
    }
  } catch (err) {
    console.error(err);
  }
}

async function deleteDevice(deviceId) {
  if (!confirm('이 개인 기기를 삭제하시겠습니까?')) return;
  try {
    const res = await fetch(`${API_BASE}/devices/${deviceId}`, { method: 'DELETE' });
    if (res.ok) {
      loadUsersAndDevices();
    }
  } catch (err) {
    console.error(err);
  }
}

async function deleteEquipment(equipmentId) {
  if (!confirm('이 훈련 전용 장비를 삭제하시겠습니까?')) return;
  try {
    const res = await fetch(`${API_BASE}/equipments/${equipmentId}`, { method: 'DELETE' });
    if (res.ok) {
      loadTrainingEquipments();
    }
  } catch (err) {
    console.error(err);
  }
}

async function resetUserPassword(userId, userName) {
  if (!confirm(`${userName || '해당 사용자'}의 비밀번호를 초기화할까요?\n새 임시 비밀번호가 발급되며, 최초 로그인 시 변경이 강제됩니다.`)) return;
  try {
    const res = await fetch(`${API_BASE}/users/${userId}/reset-password`, { method: 'POST' });
    if (!res.ok) { alert('비밀번호 초기화에 실패하였습니다.'); return; }
    // 새 임시 비밀번호는 사용자 카드에 표시됩니다(변경 전까지 복사 가능). 목록 새로고침.
    if (typeof loadUsersAndDevices === 'function') {
      await loadUsersAndDevices();
    } else {
      window.location.reload();
    }
  } catch (err) {
    console.error(err);
    alert('비밀번호 초기화 중 오류가 발생했습니다.');
  }
}
window.resetUserPassword = resetUserPassword;

async function setUserPassword(userId, userName) {
  const pw = prompt(`${userName || '해당 사용자'}의 새 비밀번호를 직접 입력하세요 (8자 이상).\n직접 설정하면 임시 비밀번호가 해제되어 최초 로그인 시 변경하지 않아도 됩니다.`);
  if (pw === null) return;  // 취소
  if (pw.length < 8) { alert('비밀번호는 8자 이상이어야 합니다.'); return; }
  try {
    const res = await fetch(`${API_BASE}/users/${userId}/set-password`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password: pw }),
    });
    if (!res.ok) { alert('비밀번호 설정에 실패하였습니다.'); return; }
    alert('비밀번호가 설정되었습니다. 이 사용자는 최초 로그인 시 변경하지 않아도 됩니다.');
    if (typeof loadUsersAndDevices === 'function') {
      await loadUsersAndDevices();
    } else {
      window.location.reload();
    }
  } catch (err) {
    console.error(err);
    alert('비밀번호 설정 중 오류가 발생했습니다.');
  }
}
window.setUserPassword = setUserPassword;

async function deleteUser(userId) {
  if (!confirm('이 사용자 및 연결된 기기를 모두 삭제하시겠습니까?')) return;
  try {
    const res = await fetch(`${API_BASE}/users/${userId}`, { method: 'DELETE' });
    if (res.ok) {
      window.location.reload();
    }
  } catch (err) {
    console.error(err);
  }
}

/* 5. Beacon Simulator Playground (is_simulation = true) */
async function simulatePixel() {
  const token = `TE-SIM-PIXEL-${Date.now()}`;
  await fetch(`${API_BASE}/track/pixel?token=${encodeURIComponent(token)}&user_email=${encodeURIComponent('user1@ransomguard.com')}&is_simulation=true`);
  alert(`[시뮬레이터] 1x1 트래킹 픽셀 이메일 개봉(Open) 모의 요청이 전송되었습니다.`);
  loadRecentEvents(true);
  loadOverviewStats();
}

async function simulateClick() {
  const token = `TE-SIM-CLICK-${Date.now()}`;
  await fetch(`/result-view?token=${encodeURIComponent(token)}&tracks=link_click&user_email=${encodeURIComponent('user2@ransomguard.com')}&is_simulation=true`);
  alert(`[시뮬레이터] 메일 내 링크 클릭(Click) 모의 요청이 전송되었습니다.`);
  loadRecentEvents(true);
  loadOverviewStats();
}

async function simulateFormSubmit() {
  const token = `TE-SIM-FORM-${Date.now()}`;
  const res = await fetch(`${API_BASE}/track/submit`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      token: token,
      user_email: 'user3@ransomguard.com',
      submitted_email_or_id: 'user3@ransomguard.com',
      submitted_password: 'SuperSecretPassword123!',
      is_simulation: true
    })
  });
  const data = await res.json();
  alert(`[시뮬레이터] 이메일 폼 비밀번호 입력 시도가 로깅되었습니다.\n결과: ${data.message}`);
  loadRecentEvents(true);
  loadOverviewStats();
}

async function simulateDuckyBeacon() {
  const token = 'TE-RUBBERDUCKY-001';
  const res = await fetch(`${API_BASE}/track/beacon`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      token: token,
      user_email: 'user4@ransomguard.com',
      secret_token: 'rg_ducky_secret_beacon_2026',
      hostname: 'VICTIM-PC-SIMULATOR',
      is_simulation: true
    })
  });
  if (res.ok) {
    alert('[시뮬레이터] USB 러버더키 비콘 신호가 수신되어 시뮬레이션 전용 피드에 기록되었습니다!');
    loadRecentEvents(true);
    loadOverviewStats();
  } else {
    alert('비콘 시크릿 토큰 인증 실패');
  }
}

async function simulateWifiConnect() {
  const token = 'TE-SIM-WIFI-001';
  const mac = 'AA:BB:CC:11:22:33';
  const ssid = 'Company_Free_WiFi';
  const bssid = '00:13:37:AA:BB:CC';
  const res = await fetch(`${API_BASE}/track/wifi`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      token: token,
      user_email: 'user6@ransomguard.com',
      mac_or_serial: mac,
      ssid: ssid,
      bssid: bssid,
      is_simulation: true
    })
  });
  await fetch(`${API_BASE}/track/wifi-pro`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      token: token,
      bssid: bssid,
      mac_or_serial: mac,
      ssid: ssid,
      ip: '192.168.4.12',
      hostname: 'SIM-LAPTOP-06',
      dns_queries: ['intranet.company.local', 'mail.naver.com', 'accounts.kakao.com'],
      packets: 148,
      bytes: 94210,
      connected_seconds: 34.5,
      user_email: 'user6@ransomguard.com',
      is_simulation: true
    })
  });
  const data = await res.json();
  alert(`[시뮬레이터] 악성 Wi-Fi 접속 및 Wi-Fi Pro 상세 패킷/DNS 로그 모의 요청이 전송되었습니다.\n결과: ${data.message || data.status}`);
  loadRecentEvents(true);
  loadOverviewStats();
}

/* 6. 이메일 템플릿 미리보기 (선택한 템플릿만 반영) */
function updateEmailTemplatePreview() {
  const templateSelect = document.getElementById('sendEmailTemplateSelect');
  const iframe = document.getElementById('emailTemplatePreviewIframe');
  if (!templateSelect || !iframe) return;

  const templateId = templateSelect.value || 'naver_new_env_login';
  iframe.src = `${API_BASE}/emails/template/preview?template_id=${templateId}`;
}
window.updateEmailTemplatePreview = updateEmailTemplatePreview;

/* 미리보기 iframe 높이를 내용에 맞춰 조절 (동일 출처라 contentDocument 접근 가능, 내부 스크롤 제거) */
function resizePreviewIframe() {
  const iframe = document.getElementById('emailTemplatePreviewIframe');
  if (!iframe) return;
  try {
    const doc = iframe.contentDocument || (iframe.contentWindow && iframe.contentWindow.document);
    if (!doc || !doc.body) return;
    // 먼저 높이를 줄여 scrollHeight가 현재 iframe 크기가 아닌 '내용' 높이를 반영하도록 함
    // (리셋하지 않으면 더 짧은 템플릿으로 바꿔도 높이가 줄어들지 않음)
    iframe.style.height = '0px';
    const h = doc.body.scrollHeight;
    iframe.style.height = (h + 4) + 'px';
  } catch (e) {
    // 교차 출처 등 접근 불가 시 기본 높이 유지
  }
}
window.resizePreviewIframe = resizePreviewIframe;

/* 7. Security Awareness Campaigns Management */
function openAddCampaignModal() {
  editingCampaignId = null;
  const form = document.getElementById('addCampaignForm');
  if (form) form.reset();
  const titleEl = document.getElementById('campaignModalTitle');
  if (titleEl) titleEl.innerText = '신규 훈련 캠페인 생성';
  const submitEl = document.getElementById('campaignModalSubmitBtn');
  if (submitEl) submitEl.innerText = '캠페인 생성하기';

  const modal = document.getElementById('addCampaignModal');
  if (modal) modal.classList.add('open');
  const allRadio = document.querySelector('input[name="campaignTargetType"][value="all"]');
  if (allRadio) allRadio.checked = true;
  onCampaignTargetTypeChange('all');
  onCampaignRedirectInput('');
  initCampaignComboboxes();
}

function openEditCampaignModal(campaignId) {
  const c = _campaignCache.find(x => x.id === campaignId);
  if (!c) { alert('캠페인 정보를 찾을 수 없습니다. 목록을 새로고침해 주세요.'); return; }
  editingCampaignId = campaignId;

  document.getElementById('campaignNameInput').value = c.name || '';
  document.getElementById('campaignDescInput').value = c.description || '';
  const rInput = document.getElementById('campaignRedirectInput');
  if (rInput) rInput.value = c.redirect_url || '';
  onCampaignRedirectInput(c.redirect_url || '');
  const errInput = document.getElementById('campaignErrorMsgInput');
  if (errInput) errInput.value = c.error_msg || '';
  const tmplSel = document.getElementById('campaignTemplateSelect');
  if (tmplSel && c.template_code) tmplSel.value = c.template_code;

  const targetType = c.target_type || 'all';
  const radio = document.querySelector(`input[name="campaignTargetType"][value="${targetType}"]`);
  if (radio) radio.checked = true;
  onCampaignTargetTypeChange(targetType);

  // 콤보박스를 초기화(선택 해제)한 뒤 기존 대상 참조값을 선택 상태로 복원
  initCampaignComboboxes();
  _applyCampaignTargetRefs(targetType, c.target_refs || []);

  document.getElementById('campaignModalTitle').innerText = '캠페인 정보 수정';
  document.getElementById('campaignModalSubmitBtn').innerText = '수정 저장';

  const modal = document.getElementById('addCampaignModal');
  if (modal) modal.classList.add('open');
}

function _applyCampaignTargetRefs(targetType, refs) {
  const map = { departments: 'campaignDeptMultiSelect', users: 'campaignUserMultiSelect' };
  const selId = map[targetType];
  if (!selId) return;
  const sel = document.getElementById(selId);
  if (!sel) return;
  const refSet = new Set((refs || []).map(r => String(r)));
  Array.from(sel.options).forEach(o => { o.selected = refSet.has(String(o.value)); });
  const comboKey = targetType === 'departments' ? 'dept' : 'user';
  const combo = document.querySelector(`#addCampaignModal .combobox[data-combo="${comboKey}"]`);
  if (combo && combo._render) combo._render();
}

function closeAddCampaignModal() {
  editingCampaignId = null;
  const modal = document.getElementById('addCampaignModal');
  if (modal) modal.classList.remove('open');
}

const COMBO_SELECT_MAP = { dept: 'campaignDeptMultiSelect', user: 'campaignUserMultiSelect' };

function setupCombobox(comboEl) {
  const select = document.getElementById(COMBO_SELECT_MAP[comboEl.dataset.combo]);
  if (!select) return;
  const control = comboEl.querySelector('[data-combo-control]');
  const input = comboEl.querySelector('[data-combo-input]');
  const dropdown = comboEl.querySelector('[data-combo-dropdown]');

  function render() {
    // 선택된 칩 갱신 (입력란 앞에 배치)
    control.querySelectorAll('.combo-chip').forEach(c => c.remove());
    Array.from(select.options).filter(o => o.selected).forEach(o => {
      const chip = document.createElement('span');
      chip.className = 'combo-chip';
      chip.innerHTML = `<span>${o.textContent}</span><span class="combo-chip-x">&times;</span>`;
      chip.querySelector('.combo-chip-x').addEventListener('click', (e) => {
        e.stopPropagation();
        o.selected = false;
        render();
      });
      control.insertBefore(chip, input);
    });
    renderDropdown();
  }

  function renderDropdown() {
    const q = input.value.trim().toLowerCase();
    const available = Array.from(select.options).filter(o => !o.selected && o.textContent.toLowerCase().includes(q));
    if (available.length === 0) {
      dropdown.innerHTML = `<div class="combo-empty">${select.options.length && Array.from(select.options).every(o => o.selected) ? '모두 선택되었습니다.' : '일치하는 항목이 없습니다.'}</div>`;
      return;
    }
    dropdown.innerHTML = '';
    available.forEach(o => {
      const item = document.createElement('div');
      item.className = 'combo-option';
      item.textContent = o.textContent;
      item.addEventListener('mousedown', (e) => {
        e.preventDefault();
        o.selected = true;
        input.value = '';
        render();
        input.focus();
      });
      dropdown.appendChild(item);
    });
  }

  if (!comboEl.dataset.bound) {
    control.addEventListener('click', () => input.focus());
    input.addEventListener('focus', () => { renderDropdown(); dropdown.classList.add('open'); });
    input.addEventListener('input', renderDropdown);
    document.addEventListener('click', (e) => {
      if (!comboEl.contains(e.target)) dropdown.classList.remove('open');
    });
    comboEl.dataset.bound = '1';
  }
  comboEl._render = render;
  render();
}

function initCampaignComboboxes() {
  // 선택 상태 초기화 후 콤보박스 UI 재구성
  ['campaignDeptMultiSelect', 'campaignUserMultiSelect'].forEach(id => {
    const sel = document.getElementById(id);
    if (sel) Array.from(sel.options).forEach(o => (o.selected = false));
  });
  document.querySelectorAll('#addCampaignModal .combobox[data-combo]').forEach(setupCombobox);
}

function onCampaignTargetTypeChange(value) {
  const deptGroup = document.getElementById('campaignDeptGroup');
  const userGroup = document.getElementById('campaignUserGroup');
  if (deptGroup) deptGroup.style.display = (value === 'departments') ? 'block' : 'none';
  if (userGroup) userGroup.style.display = (value === 'users') ? 'block' : 'none';
}
window.onCampaignTargetTypeChange = onCampaignTargetTypeChange;

function onCampaignRedirectInput(val) {
  const badge = document.getElementById('campaignRedirectStatusBadge');
  const hasVal = Boolean(val && val.trim().length > 0);
  if (badge) {
    if (hasVal) {
      badge.textContent = '활성화됨';
      badge.style.background = 'rgba(16, 185, 129, 0.2)';
      badge.style.color = '#34d399';
      badge.style.borderColor = '#10b981';
    } else {
      badge.textContent = '비활성화';
      badge.style.background = 'rgba(148, 163, 184, 0.2)';
      badge.style.color = '#cbd5e1';
      badge.style.borderColor = '#475569';
    }
  }
}
window.onCampaignRedirectInput = onCampaignRedirectInput;

function getSelectedValues(selectId) {
  const el = document.getElementById(selectId);
  if (!el) return [];
  return Array.from(el.selectedOptions).map(o => o.value);
}

async function handleAddCampaignSubmit(e) {
  e.preventDefault();
  const name = document.getElementById('campaignNameInput').value;
  const template_code = document.getElementById('campaignTemplateSelect').value;
  const description = document.getElementById('campaignDescInput').value;
  const redirect_url = (document.getElementById('campaignRedirectInput') ? document.getElementById('campaignRedirectInput').value.trim() : '') || null;
  const error_msg = (document.getElementById('campaignErrorMsgInput') ? document.getElementById('campaignErrorMsgInput').value.trim() : '') || null;
  const target_type = (document.querySelector('input[name="campaignTargetType"]:checked') || {}).value || 'all';

  let target_refs = [];
  if (target_type === 'departments') {
    target_refs = getSelectedValues('campaignDeptMultiSelect');
    if (target_refs.length === 0) { alert('대상 부서를 1개 이상 선택하세요.'); return; }
  } else if (target_type === 'users') {
    target_refs = getSelectedValues('campaignUserMultiSelect').map(v => parseInt(v, 10));
    if (target_refs.length === 0) { alert('대상 직원을 1명 이상 선택하세요.'); return; }
  }

  const isEdit = editingCampaignId !== null;
  const url = isEdit ? `${API_BASE}/campaigns/${editingCampaignId}` : `${API_BASE}/campaigns/`;
  const method = isEdit ? 'PATCH' : 'POST';

  try {
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, template_code, description, target_type, target_refs, redirect_url, error_msg })
    });

    if (res.ok) {
      closeAddCampaignModal();
      document.getElementById('addCampaignForm').reset();
      onCampaignTargetTypeChange('all');
      loadCampaigns();
    } else {
      alert(isEdit ? '캠페인 수정에 실패했습니다.' : '캠페인 생성에 실패했습니다.');
    }
  } catch (err) {
    console.error('Failed to save campaign:', err);
    alert('캠페인 저장 중 오류가 발생했습니다.');
  }
}

async function loadCampaigns() {
  const container = document.getElementById('campaignListGrid');
  if (!container) return;

  try {
    const res = await fetch(`${API_BASE}/campaigns/`);
    if (!res.ok) return;
    const campaigns = await res.json();
    _campaignCache = campaigns;

    if (campaigns.length === 0) {
      container.innerHTML = `
        <div class="glass-card" style="grid-column: 1 / -1; text-align: center; padding: 3rem 1rem;">
          <i class="fa-solid fa-flag" style="font-size: 2.5rem; color: var(--text-sub); margin-bottom: 1rem;"></i>
          <h4 style="color: #fff; margin-bottom: 0.5rem;">등록된 보안 훈련 캠페인이 없습니다.</h4>
          <p style="color: var(--text-sub); font-size: 0.88rem; margin-bottom: 1.5rem;">새로운 사내 보안 인식 훈련 캠페인을 등록하고 임직원 참여율을 모니터링해보세요.</p>
          <button class="btn btn-primary" onclick="openAddCampaignModal()">
            <i class="fa-solid fa-plus"></i> 신규 훈련 캠페인 생성
          </button>
        </div>
      `;
      return;
    }

    const statusBadgeMap = {
      'draft': { label: '초안 (준비중)', class: 'badge', style: 'background: rgba(100, 116, 139, 0.2); color: #cbd5e1; border: 1px solid #64748b;' },
      'scheduled': { label: '예정됨', class: 'badge', style: 'background: rgba(59, 130, 246, 0.2); color: #60a5fa; border: 1px solid #3b82f6;' },
      'running': { label: '진행 중', class: 'badge', style: 'background: rgba(16, 185, 129, 0.2); color: #34d399; border: 1px solid #10b981;' },
      'completed': { label: '완료됨', class: 'badge', style: 'background: rgba(139, 92, 246, 0.2); color: #c084fc; border: 1px solid #8b5cf6;' }
    };

    container.innerHTML = campaigns.map(c => {
      const statusInfo = statusBadgeMap[c.status] || { label: c.status, class: 'badge', style: '' };
      const createdStr = new Date(c.created_at).toLocaleString();
      const startedStr = c.started_at ? new Date(c.started_at).toLocaleString() : '미시작';
      const endedStr = c.ended_at ? new Date(c.ended_at).toLocaleString() : '-';

      return `
        <div class="glass-card" style="display: flex; flex-direction: column; justify-content: space-between; border-top: 4px solid var(--primary);">
          <div>
            <div style="display: flex; align-items: center; justify-content: space-between; margin-bottom: 0.75rem;">
              <span class="${statusInfo.class}" style="${statusInfo.style}">${statusInfo.label}</span>
              <div style="display: flex; gap: 0.4rem;">
                <button class="btn btn-secondary btn-sm" onclick="openEventLogModal('캠페인 이벤트', {campaign_id: ${c.id}}, '${(c.name || '').replace(/'/g, "\\'")}')" title="이 캠페인의 관련 이벤트 로그 보기">
                  <i class="fa-solid fa-list-ul" style="color: var(--primary);"></i>
                </button>
                <button class="btn btn-secondary btn-sm" onclick="openEditCampaignModal(${c.id})" title="캠페인 정보 수정">
                  <i class="fa-solid fa-pen" style="color: var(--secondary);"></i>
                </button>
                <button class="btn btn-secondary btn-sm" onclick="deleteCampaign(${c.id})" title="캠페인 삭제">
                  <i class="fa-solid fa-trash" style="color: var(--danger);"></i>
                </button>
              </div>
            </div>
            <h4 style="font-size: 1.1rem; color: #fff; margin-bottom: 0.5rem; font-weight: 600;">${c.name}</h4>
            <p style="font-size: 0.85rem; color: var(--text-sub); margin-bottom: 1rem; line-height: 1.4;">${c.description || '설명 없음'}</p>

            <div style="background: rgba(15, 23, 42, 0.4); padding: 0.75rem; border-radius: 8px; border: 1px solid var(--border-color); font-size: 0.82rem; margin-bottom: 1rem;">
              <div style="display: flex; justify-content: space-between; margin-bottom: 0.35rem;">
                <span style="color: var(--text-sub);">🎯 훈련 대상 부서:</span>
                <span style="color: #fff; font-weight: 500;">${c.target_department || '전체'}</span>
              </div>
              <div style="display: flex; justify-content: space-between; margin-bottom: 0.35rem;">
                <span style="color: var(--text-sub);">🪝 이메일 템플릿:</span>
                <span style="color: var(--secondary); font-weight: 500;">${c.template_code || '미지정'}</span>
              </div>
              ${c.redirect_url ? `
              <div style="display: flex; justify-content: space-between; align-items: center; border-top: 1px dashed rgba(255,255,255,0.08); padding-top: 0.35rem;">
                <span style="color: var(--text-sub);">🔗 리다이렉트 URL:</span>
                <span style="color: #38bdf8; font-weight: 500; font-family: monospace; font-size: 0.78rem; max-width: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;" title="${_evtEsc(c.redirect_url)}">${_evtEsc(c.redirect_url)}</span>
              </div>` : ''}
              ${c.error_msg ? `
              <div style="display: flex; justify-content: space-between; align-items: center; border-top: 1px dashed rgba(255,255,255,0.08); padding-top: 0.35rem;">
                <span style="color: var(--text-sub);">⚠️ 폼 에러 문구:</span>
                <span style="color: #fbbf24; font-weight: 500; font-size: 0.78rem; max-width: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;" title="${_evtEsc(c.error_msg)}">${_evtEsc(c.error_msg)}</span>
              </div>` : ''}
            </div>

            ${renderCampaignMetrics(c.metrics)}
          </div>

          <div>
            <div style="font-size: 0.75rem; color: var(--text-muted); margin-bottom: 0.75rem; display: flex; flex-direction: column; gap: 0.2rem;">
              <div>생성일: ${createdStr}</div>
              ${c.started_at ? `<div>시작일: ${startedStr}</div>` : ''}
              ${c.ended_at ? `<div>종료일: ${endedStr}</div>` : ''}
            </div>

            <div style="display: flex; gap: 0.5rem; border-top: 1px solid var(--border-color); padding-top: 0.75rem; align-items: center;">
              <select class="form-control" style="font-size: 0.8rem; padding: 0.4rem 0.6rem; flex: 1;" onchange="updateCampaignStatus(${c.id}, this.value)">
                <option value="draft" ${c.status === 'draft' ? 'selected' : ''}>상태: 초안 (준비중)</option>
                <option value="scheduled" ${c.status === 'scheduled' ? 'selected' : ''}>상태: 예정됨</option>
                <option value="running" ${c.status === 'running' ? 'selected' : ''}>상태: 진행 중 (실행)</option>
                <option value="completed" ${c.status === 'completed' ? 'selected' : ''}>상태: 완료됨 (종료)</option>
              </select>
              <button class="btn btn-primary btn-sm" style="white-space: nowrap;" onclick="launchCampaign(${c.id}, '${(c.name || '').replace(/'/g, "\\'")}')" ${c.status === 'completed' ? 'disabled' : ''} title="대상자에게 훈련용 이메일 발송">
                <i class="fa-solid fa-rocket"></i> 실행
              </button>
            </div>
          </div>
        </div>
      `;
    }).join('');
  } catch (err) {
    console.error('Failed to load campaigns:', err);
  }
}

function renderCampaignMetrics(m) {
  if (!m) return '';
  const cell = (label, value, color) => `
    <div style="flex:1; text-align:center;">
      <div style="font-size:1.05rem; font-weight:700; color:${color};">${value}</div>
      <div style="font-size:0.68rem; color:var(--text-sub);">${label}</div>
    </div>`;
  return `
    <div style="display:flex; gap:0.4rem; background:rgba(15,23,42,0.4); padding:0.6rem; border-radius:8px; border:1px solid var(--border-color); margin-bottom:1rem;">
      ${cell('타깃', m.total_targets, '#fff')}
      ${cell('열람', `${m.opened}<span style="font-size:0.65rem;color:var(--text-sub);"> (${m.open_rate}%)</span>`, '#22d3ee')}
      ${cell('클릭', `${m.clicked}<span style="font-size:0.65rem;color:var(--text-sub);"> (${m.click_rate}%)</span>`, '#fbbf24')}
      ${cell('제출', `${m.submitted}<span style="font-size:0.65rem;color:var(--text-sub);"> (${m.submit_rate}%)</span>`, '#f87171')}
    </div>`;
}

async function launchCampaign(campaignId, name) {
  if (!confirm(`'${name}' 캠페인을 실행하여 대상 임직원에게 훈련용 이메일을 발송하시겠습니까?`)) return;
  try {
    const res = await fetch(`${API_BASE}/campaigns/${campaignId}/launch`, { method: 'POST' });
    const data = await res.json();
    if (res.ok) {
      alert(data.message || `[캠페인 실행] 대상 ${data.target_count}명 중 ${data.sent_count}건 발송 완료`);
      loadCampaigns();
    } else {
      alert(`캠페인 실행 실패: ${data.detail || '알 수 없는 오류'}`);
    }
  } catch (err) {
    console.error('Failed to launch campaign:', err);
  }
}

async function updateCampaignStatus(campaignId, status) {
  try {
    const res = await fetch(`${API_BASE}/campaigns/${campaignId}/status`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status })
    });

    if (res.ok) {
      loadCampaigns();
    } else {
      alert('캠페인 상태 변경 실패');
    }
  } catch (err) {
    console.error('Failed to update campaign status:', err);
  }
}

async function deleteCampaign(campaignId) {
  if (!confirm('이 보안 훈련 캠페인을 삭제하시겠습니까?')) return;
  try {
    const res = await fetch(`${API_BASE}/campaigns/${campaignId}`, { method: 'DELETE' });
    if (res.ok) {
      loadCampaigns();
    } else {
      alert('캠페인 삭제 실패');
    }
  } catch (err) {
    console.error('Failed to delete campaign:', err);
  }
}

window.openAddCampaignModal = openAddCampaignModal;
window.closeAddCampaignModal = closeAddCampaignModal;
window.handleAddCampaignSubmit = handleAddCampaignSubmit;
window.updateCampaignStatus = updateCampaignStatus;
window.deleteCampaign = deleteCampaign;
window.launchCampaign = launchCampaign;
window.openEditUserModal = openEditUserModal;
window.openEditDeviceModal = openEditDeviceModal;
window.openEditEquipmentModal = openEditEquipmentModal;
window.openEditCampaignModal = openEditCampaignModal;

/* Sidebar Navigation Accordion Submenu Toggle */
function toggleNavSubmenu(btn) {
  const isOpened = btn.classList.contains('opened');
  const subMenu = btn.nextElementSibling;

  if (isOpened) {
    btn.classList.remove('opened');
    if (subMenu) subMenu.classList.remove('open');
  } else {
    btn.classList.add('opened');
    if (subMenu) subMenu.classList.add('open');
  }
}
window.toggleNavSubmenu = toggleNavSubmenu;

/* =========================================================================
 * 공통: tbody 기반 무한 스크롤 (IntersectionObserver 센티넬)
 *  - fetchPage(beforeId) -> Promise<item[]> (item은 반드시 숫자 id 포함)
 *  - renderRow(item) -> <tr> 문자열
 * ========================================================================= */
function createInfiniteList({ tbodyId, colspan, emptyText, fetchPage, renderRow, pageSize = 30 }) {
  const tbody = document.getElementById(tbodyId);
  if (!tbody) return null;
  const state = { minId: null, done: false, loading: false, count: 0, observer: null, sentinel: null };

  function _removeSentinel() {
    if (state.sentinel) { state.sentinel.remove(); state.sentinel = null; }
  }
  function _ensureSentinel() {
    if (state.done) { _removeSentinel(); return; }
    if (!state.sentinel) {
      state.sentinel = document.createElement('tr');
      state.sentinel.innerHTML = `<td colspan="${colspan}" style="height:1px;padding:0;border:0;"></td>`;
    }
    tbody.appendChild(state.sentinel);  // 항상 맨 끝 유지
    if (!state.observer) {
      state.observer = new IntersectionObserver((entries) => {
        if (entries.some(en => en.isIntersecting)) loadMore();
      }, { rootMargin: '150px' });
    }
    state.observer.observe(state.sentinel);
  }

  async function loadMore() {
    if (state.loading || state.done) return;
    state.loading = true;
    try {
      const items = await fetchPage(state.minId);
      if (items && items.length) {
        if (state.sentinel) state.sentinel.remove();  // 새 행을 센티넬 앞에 넣기 위해 잠시 분리
        tbody.insertAdjacentHTML('beforeend', items.map(renderRow).join(''));
        state.minId = items[items.length - 1].id;
        state.count += items.length;
      }
      if (!items || items.length < pageSize) state.done = true;
    } catch (e) {
      console.error('infinite load failed:', e);
      state.done = true;  // 반복 실패 방지
    }
    state.loading = false;
    _ensureSentinel();
    if (state.count === 0 && state.done) {
      tbody.innerHTML = `<tr><td colspan="${colspan}" style="text-align:center;color:var(--text-sub);padding:2rem;">${emptyText}</td></tr>`;
    }
  }

  async function reset() {
    state.minId = null; state.done = false; state.loading = false; state.count = 0;
    if (state.observer) state.observer.disconnect();
    _removeSentinel();
    tbody.innerHTML = '';
    await loadMore();
  }
  return { reset, loadMore };
}
window.createInfiniteList = createInfiniteList;

function _dispatchRowHTML(d, withCampaign) {
  const simTag = d.is_simulation ? `<span class="badge" style="background: rgba(148, 163, 184, 0.2); color: #cbd5e1; border: 1px solid #475569; margin-right: 4px;">TEST SIM</span>` : '';
  const tokenCell = `<td style="font-family: monospace; color: var(--secondary); font-size: 0.82rem; cursor: pointer; text-decoration: underline dotted;" title="클릭: 이 메일 토큰의 관련 이벤트 보기" onclick="openEventLogModal('발송 메일 이벤트', {token: '${d.email_token}'}, '${(d.target_name || '').replace(/'/g, "\\'")} · ${d.email_token}')">${d.email_token}</td>`;
  const campaignCell = withCampaign ? `<td style="font-weight: 500; color: #fff;">${d.campaign_name || '-'}</td>` : '';
  return `
    <tr>
      ${campaignCell}
      ${tokenCell}
      <td>${d.target_name} <span style="font-size: 0.8rem; color: var(--text-sub);">(${d.target_email})</span></td>
      ${withCampaign ? '' : `<td style="font-weight: 500;">${d.subject}</td>`}
      <td style="font-size: 0.8rem; color: var(--text-sub);">${d.template_id}</td>
      <td>${simTag}${_dispatchStatusBadge(d.status)}</td>
      <td style="font-size: 0.8rem; color: var(--text-sub);">${d.sent_at || '-'}</td>
    </tr>
  `;
}

/* Email Dispatch History Loader (무한 스크롤) */
let _emailDispatchList = null;
async function loadEmailDispatches() {
  if (!document.getElementById('emailDispatchTableBody')) return;
  _emailDispatchList = createInfiniteList({
    tbodyId: 'emailDispatchTableBody',
    colspan: 6,
    emptyText: '발송된 훈련 이메일 내역이 없습니다.',
    fetchPage: async (beforeId) => {
      let url = `${API_BASE}/emails/dispatches?limit=30`;
      if (!getIncludeSimulationState()) url += `&is_simulation=false`;
      if (beforeId != null) url += `&before_id=${beforeId}`;
      const res = await fetch(url);
      return res.ok ? res.json() : [];
    },
    renderRow: (d) => _dispatchRowHTML(d, false),
  });
  if (_emailDispatchList) await _emailDispatchList.reset();
}
window.loadEmailDispatches = loadEmailDispatches;

function _dispatchStatusBadge(status) {
  if (status === 'sent' || status === 'delivered') {
    return `<span class="badge" style="background: rgba(16, 185, 129, 0.2); color: #34d399; border: 1px solid #10b981;">${status === 'delivered' ? '수신 완료' : '발송 완료'}</span>`;
  }
  if (status === 'failed') {
    return `<span class="badge" style="background: rgba(239, 68, 68, 0.2); color: #f87171; border: 1px solid #ef4444;">전송 실패</span>`;
  }
  return `<span class="badge" style="background: rgba(59, 130, 246, 0.2); color: #60a5fa; border: 1px solid #3b82f6;">${status}</span>`;
}

let _campaignDispatchList = null;
async function loadCampaignDispatches() {
  if (!document.getElementById('campaignDispatchTableBody')) return;
  _campaignDispatchList = createInfiniteList({
    tbodyId: 'campaignDispatchTableBody',
    colspan: 6,
    emptyText: '캠페인으로 발송된 메일이 아직 없습니다. 캠페인 관리에서 캠페인을 실행해 보세요.',
    fetchPage: async (beforeId) => {
      let url = `${API_BASE}/emails/dispatches?campaign_only=true&limit=30`;
      if (beforeId != null) url += `&before_id=${beforeId}`;
      const res = await fetch(url);
      return res.ok ? res.json() : [];
    },
    renderRow: (d) => _dispatchRowHTML(d, true),
  });
  if (_campaignDispatchList) await _campaignDispatchList.reset();
}
window.loadCampaignDispatches = loadCampaignDispatches;

function _wifiEventRowHTML(evt) {
  const _d = new Date(evt.timestamp);
  const _p = (n) => String(n).padStart(2, '0');
  const timeStr = isNaN(_d.getTime())
    ? _evtEsc(evt.timestamp || '-')
    : `${_d.getFullYear()}-${_p(_d.getMonth() + 1)}-${_p(_d.getDate())} ${_p(_d.getHours())}:${_p(_d.getMinutes())}:${_p(_d.getSeconds())}`;

  const d = evt.payload_details || {};
  const macVal = d.mac_or_serial || d.mac_address || '';
  const ssid = d.ssid || '';
  const bssid = d.bssid || '';
  const who = d.user_name || d.user_email || (evt.user_id ? `user #${evt.user_id}` : '미식별 단말');
  const isUnreg = d.user_status === 'unregistered' || (!evt.user_id && (d.raw_email || d.user_email || macVal));

  const simTag = evt.is_simulation
    ? `<span class="badge" style="background: rgba(148, 163, 184, 0.2); color: #cbd5e1; border: 1px solid #475569; margin-right: 4px;">TEST SIM</span>`
    : '';
  const unregTag = isUnreg
    ? `<span class="badge" style="background: rgba(239, 68, 68, 0.2); color: #f87171; border: 1px solid #ef4444; margin-right: 4px;">미등록 단말</span>`
    : '';

  const eqLabel = d.equipment_name || evt.token || '-';
  const clickCall = `openWifiProModalFromEvent(${Number(evt.id) || 0}, ${evt.user_id != null ? Number(evt.user_id) : 'null'}, '${_evtEsc(macVal)}', '${_evtEsc(ssid)}', '${_evtEsc(bssid)}', '${_evtEsc(who)}')`;

  return `
    <tr style="cursor: pointer; border-bottom: 1px solid var(--border-color); transition: background 0.15s;" onmouseover="this.style.background='rgba(56, 189, 248, 0.06)'" onmouseout="this.style.background='transparent'" onclick="${clickCall}" title="클릭하여 연결된 Wi-Fi Pro 상세 패킷·DNS 로그 조회">
      <td style="padding: 0.75rem 0.5rem; font-weight: 600; color: #fff;">
        ${simTag}${unregTag}${_evtEsc(who)}
        ${d.device_name ? `<div style="font-size: 0.75rem; color: var(--text-sub); font-weight: 400;">기기: ${_evtEsc(d.device_name)}</div>` : ''}
      </td>
      <td style="padding: 0.75rem 0.5rem; font-family: monospace; color: var(--secondary); font-size: 0.84rem;">
        ${macVal ? _evtEsc(macVal) : '<span style="color: var(--text-sub);">-</span>'}
      </td>
      <td style="padding: 0.75rem 0.5rem;">
        <div style="font-weight: 600; color: #38bdf8;">${ssid ? _evtEsc(ssid) : '-'}</div>
        ${bssid ? `<div style="font-size: 0.75rem; font-family: monospace; color: var(--text-sub);">BSSID: ${_evtEsc(bssid)}</div>` : ''}
      </td>
      <td style="padding: 0.75rem 0.5rem; font-size: 0.82rem; color: var(--text-sub);">
        ${_evtEsc(eqLabel)}
      </td>
      <td style="padding: 0.75rem 0.5rem; font-family: monospace; font-size: 0.82rem; color: var(--text-main);">
        ${_evtEsc(evt.ip_address || '-')}
      </td>
      <td style="padding: 0.75rem 0.5rem; font-size: 0.8rem; color: var(--text-sub); white-space: nowrap;">
        ${timeStr}
      </td>
      <td style="padding: 0.75rem 0.5rem; white-space: nowrap;">
        <span style="font-size: 0.75rem; padding: 3px 9px; border-radius: 999px; background: rgba(56, 189, 248, 0.14); color: #38bdf8; border: 1px solid rgba(56, 189, 248, 0.35);">
          <i class="fa-solid fa-satellite-dish"></i> 연결 이벤트 보기
        </span>
      </td>
    </tr>
  `;
}

let _wifiEventLogList = null;
let _wifiEventLogLoading = false;
async function loadWifiEventLogs() {
  if (!document.getElementById('wifiEventLogTableBody') || _wifiEventLogLoading) return;
  _wifiEventLogLoading = true;
  try {
    _wifiEventLogList = createInfiniteList({
      tbodyId: 'wifiEventLogTableBody',
      colspan: 7,
      emptyText: '수집된 악성 Wi-Fi 접속 이벤트가 아직 없습니다.',
      fetchPage: async (beforeId) => {
        let url = `${API_BASE}/stats/events?event_type=wifi_connect&limit=30&include_simulation=${getIncludeSimulationState()}`;
        if (beforeId != null) url += `&before_id=${beforeId}`;
        const res = await fetch(url);
        return res.ok ? res.json() : [];
      },
      renderRow: (evt) => _wifiEventRowHTML(evt),
    });
    if (_wifiEventLogList) await _wifiEventLogList.reset();
  } finally {
    _wifiEventLogLoading = false;
  }
}
window.loadWifiEventLogs = loadWifiEventLogs;


/* =========================================================================
 * NFC 태깅 접속 이벤트 목록 및 RAW 데이터 모달
 * ========================================================================= */
const _nfcEventCache = {};

function _nfcEventRowHTML(evt) {
  _nfcEventCache[evt.id] = evt;

  const _d = new Date(evt.timestamp);
  const _p = (n) => String(n).padStart(2, '0');
  const timeStr = isNaN(_d.getTime())
    ? _evtEsc(evt.timestamp || '-')
    : `${_d.getFullYear()}-${_p(_d.getMonth() + 1)}-${_p(_d.getDate())} ${_p(_d.getHours())}:${_p(_d.getMinutes())}:${_p(_d.getSeconds())}`;

  const d = evt.payload_details || {};
  const who = d.user_name || d.user_email || (evt.user_id ? `user #${evt.user_id}` : '미식별 단말/사용자');
  const isUnreg = d.user_status === 'unregistered' || (!evt.user_id && (d.raw_email || d.user_email));

  const simTag = evt.is_simulation
    ? `<span class="badge" style="background: rgba(148, 163, 184, 0.2); color: #cbd5e1; border: 1px solid #475569; margin-right: 4px;">TEST SIM</span>`
    : '';
  const unregTag = isUnreg
    ? `<span class="badge" style="background: rgba(239, 68, 68, 0.2); color: #f87171; border: 1px solid #ef4444; margin-right: 4px;">미등록</span>`
    : '';

  const cardLabel = d.card_name || d.card_title || d.equipment_name || 'NFC 스마트 명함';
  const token = evt.token || '-';

  return `
    <tr style="cursor: pointer; border-bottom: 1px solid var(--border-color); transition: background 0.15s;" onmouseover="this.style.background='rgba(52, 211, 153, 0.06)'" onmouseout="this.style.background='transparent'" onclick="openNfcRawModal(${Number(evt.id) || 0})" title="클릭하여 원본 이벤트 데이터(JSON) 조회">
      <td style="padding: 0.75rem 0.5rem; font-weight: 600; color: #fff;">
        ${simTag}${unregTag}${_evtEsc(who)}
      </td>
      <td style="padding: 0.75rem 0.5rem;">
        <div style="font-weight: 600; color: #34d399; display: flex; align-items: center; gap: 0.4rem;">
          <i class="fa-solid fa-id-card" style="font-size: 0.85rem;"></i>
          ${_evtEsc(cardLabel)}
        </div>
        ${d.card_company ? `<div style="font-size: 0.75rem; color: var(--text-sub);">${_evtEsc(d.card_company)}</div>` : ''}
      </td>
      <td style="padding: 0.75rem 0.5rem; font-family: monospace; color: var(--secondary); font-size: 0.84rem;">
        ${_evtEsc(token)}
      </td>
      <td style="padding: 0.75rem 0.5rem; font-family: monospace; font-size: 0.82rem; color: var(--text-main);">
        ${_evtEsc(evt.ip_address || '-')}
      </td>
      <td style="padding: 0.75rem 0.5rem; font-size: 0.8rem; color: var(--text-sub); white-space: nowrap;">
        ${timeStr}
      </td>
      <td style="padding: 0.75rem 0.5rem; white-space: nowrap;">
        <span style="font-size: 0.75rem; padding: 3px 9px; border-radius: 999px; background: rgba(52, 211, 153, 0.14); color: #34d399; border: 1px solid rgba(52, 211, 153, 0.35);">
          <i class="fa-solid fa-code"></i> RAW 데이터 보기
        </span>
      </td>
    </tr>
  `;
}

function openNfcRawModal(evtId) {
  const modal = document.getElementById('eventLogModal');
  if (!modal) return;

  const evt = _nfcEventCache[evtId];
  if (!evt) {
    alert('이벤트 데이터를 찾을 수 없습니다.');
    return;
  }

  const d = evt.payload_details || {};
  const who = d.user_name || d.user_email || (evt.user_id ? `user #${evt.user_id}` : '미식별 단말/사용자');

  document.getElementById('eventLogModalTitle').textContent = '🏷️ NFC 태깅 상세 이벤트 데이터 (RAW)';
  document.getElementById('eventLogModalSub').textContent = `이벤트 ID: #${evt.id} · 대상: ${who} · 감지 시각: ${evt.timestamp || '-'}`;

  const body = document.getElementById('eventLogModalBody');
  const rawJson = JSON.stringify(evt, null, 2);

  body.innerHTML = `
    <div style="margin-bottom: 0.75rem; display: flex; justify-content: space-between; align-items: center;">
      <span style="font-size: 0.8rem; color: var(--text-sub);">
        <i class="fa-solid fa-circle-info"></i> 수집된 이벤트 원본 JSON 문자열입니다.
      </span>
      <button class="btn btn-secondary btn-sm" onclick="navigator.clipboard.writeText(decodeURIComponent('${encodeURIComponent(rawJson)}')).then(() => alert('JSON 데이터가 복사되었습니다!'))" title="JSON 복사">
        <i class="fa-solid fa-copy"></i> 복사
      </button>
    </div>
    <pre style="background: rgba(15, 23, 42, 0.9); padding: 1.25rem; border-radius: 8px; border: 1px solid var(--border-color); color: #34d399; font-family: monospace; font-size: 0.84rem; overflow-x: auto; white-space: pre-wrap; word-break: break-all; margin: 0; line-height: 1.55; max-height: 520px;"><code>${_evtEsc(rawJson)}</code></pre>
  `;

  modal.classList.add('open');
}
window.openNfcRawModal = openNfcRawModal;

let _nfcEventLogList = null;
let _nfcEventLogLoading = false;
async function loadNfcEventLogs() {
  if (!document.getElementById('nfcEventLogTableBody') || _nfcEventLogLoading) return;
  _nfcEventLogLoading = true;
  try {
    _nfcEventLogList = createInfiniteList({
      tbodyId: 'nfcEventLogTableBody',
      colspan: 6,
      emptyText: '수집된 NFC 태깅 이벤트가 아직 없습니다.',
      fetchPage: async (beforeId) => {
        let url = `${API_BASE}/stats/events?event_type=nfc_tag&limit=30&include_simulation=${getIncludeSimulationState()}`;
        if (beforeId != null) url += `&before_id=${beforeId}`;
        const res = await fetch(url);
        return res.ok ? res.json() : [];
      },
      renderRow: (evt) => _nfcEventRowHTML(evt),
    });
    if (_nfcEventLogList) await _nfcEventLogList.reset();
  } finally {
    _nfcEventLogLoading = false;
  }
}
window.loadNfcEventLogs = loadNfcEventLogs;





/* =========================================================================
 * 공통: 관련 이벤트 로그 모달 (사용자 점수 / 캠페인 / 발송 메일 / QR 공용)
 * ========================================================================= */
const EVENT_LOG_META = {
  email_open:     { name: '이메일 오픈',        icon: 'fa-envelope-open-text', color: '#22d3ee' },
  link_click:     { name: '메일 내 링크 클릭',  icon: 'fa-arrow-pointer',      color: '#fbbf24' },
  qr_scan:        { name: 'QR 코드 스캔',        icon: 'fa-qrcode',             color: '#a78bfa' },
  form_submit:    { name: '로그인 폼 제출',      icon: 'fa-key',                color: '#f87171' },
  ducky_beacon:   { name: 'USB 러버더키 비콘',   icon: 'fa-usb',                color: '#c084fc' },
  usb_drop:       { name: 'USB 드롭 열람',       icon: 'fa-floppy-disk',        color: '#e879f9' },
  wifi_connect:   { name: '악성 Wi-Fi 접속',     icon: 'fa-wifi',               color: '#38bdf8' },
  nfc_tag:        { name: 'NFC 태그',             icon: 'fa-rss',                color: '#34d399' },
};

/* ducky_beacon로 저장되는 기타/미상 장비 비콘을 장비 유형별로 세분 표시 (usb_drop은 별도 이벤트 타입) */
const BEACON_EQUIPMENT_META = {
  rubber_ducky:   { name: 'USB 러버더키 비콘',   icon: 'fa-usb' },
  wifi_pineapple: { name: 'Wi-Fi 장비 비콘',     icon: 'fa-wifi' },
  other:          { name: '훈련 장비 비콘',      icon: 'fa-microchip' },
};

function _evtEsc(s) {
  return String(s == null ? '' : s).replace(/[&<>"']/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
  ));
}

function renderEventLogRow(evt) {
  const meta = EVENT_LOG_META[evt.event_type] || { name: evt.event_type, icon: 'fa-circle-info', color: '#94a3b8' };
  const d = evt.payload_details || {};
  // 비콘은 장비 유형에 맞는 이름/아이콘로 표시 (러버더키로 획일화하지 않음)
  let displayName = meta.name;
  let displayIcon = meta.icon;
  if (evt.event_type === 'ducky_beacon') {
    const bm = BEACON_EQUIPMENT_META[d.equipment_type];
    if (bm) { displayName = bm.name; displayIcon = bm.icon; }
  }
  const who = d.user_name || d.user_email || (evt.user_id ? `user #${evt.user_id}` : '미식별');
  const tags = [];
  if (evt.is_simulation) tags.push('<span style="font-size:0.68rem; padding:1px 6px; border-radius:6px; background:rgba(148,163,184,0.2); color:#cbd5e1;">SIM</span>');
  if (d.late_event) tags.push('<span style="font-size:0.68rem; padding:1px 6px; border-radius:6px; background:rgba(239,68,68,0.15); color:#f87171;">지각</span>');
  const isWifi = evt.event_type === 'wifi_connect';
  const isForm = evt.event_type === 'form_submit';
  if (isWifi) {
    tags.push('<span style="font-size:0.68rem; padding:1px 6px; border-radius:6px; background:rgba(56,189,248,0.16); color:#38bdf8; border:1px solid rgba(56,189,248,0.35);"><i class="fa-solid fa-satellite-dish"></i> 상세 트래픽 보기</span>');
  } else if (isForm) {
    tags.push('<span style="font-size:0.68rem; padding:1px 6px; border-radius:6px; background:rgba(248,113,113,0.16); color:#f87171; border:1px solid rgba(248,113,113,0.35);"><i class="fa-solid fa-key"></i> 입력 데이터 보기</span>');
  }
  const macVal = d.mac_or_serial || d.mac_address || '';
  const sub = [];
  if (d.detection_method) sub.push(`탐지: ${_evtEsc(d.detection_method)}`);
  if (evt.ip_address) sub.push(`IP: ${_evtEsc(evt.ip_address)}`);
  if (d.via_qr) {
    const qrInfo = [];
    if (d.qr_poster) qrInfo.push(`포스터: ${_evtEsc(d.qr_poster)}`);
    if (d.qr_landing) qrInfo.push(`랜딩: ${_evtEsc(d.qr_landing)}`);
    sub.push(`유입: QR (${qrInfo.join(', ') || '코드'})`);
  } else if (d.template_id || d.email_token) {
    sub.push(`유입: 이메일 (${_evtEsc(d.template_id || '템플릿')})`);
  }
  if (d.ssid) sub.push(`SSID: ${_evtEsc(d.ssid)}`);
  if (d.bssid) sub.push(`BSSID: ${_evtEsc(d.bssid)}`);
  if (macVal) sub.push(`MAC: ${_evtEsc(macVal)}`);
  if (d.card_name) sub.push(`명함: ${_evtEsc(d.card_name)}`);
  if (d.card_company) sub.push(`회사: ${_evtEsc(d.card_company)}`);
  if (evt.event_type === 'ducky_beacon' && d.equipment_name) sub.push(`장비: ${_evtEsc(d.equipment_name)}`);
  if (evt.event_type === 'nfc_tag' && d.equipment_name) sub.push(`장비: ${_evtEsc(d.equipment_name)}`);

  let clickAttr = `style="display:flex; gap:0.75rem; align-items:flex-start; padding:0.7rem 0.85rem; border:1px solid var(--border-color); border-left:4px solid ${meta.color}; border-radius:8px; background:rgba(255,255,255,0.03);"`;
  if (isWifi) {
    clickAttr = `style="display:flex; gap:0.75rem; align-items:flex-start; padding:0.7rem 0.85rem; border:1px solid var(--border-color); border-left:4px solid ${meta.color}; border-radius:8px; background:rgba(255,255,255,0.03); cursor:pointer;" onclick="openWifiProModalFromEvent(${Number(evt.id) || 0}, ${evt.user_id != null ? Number(evt.user_id) : 'null'}, '${_evtEsc(macVal)}', '${_evtEsc(d.ssid || '')}', '${_evtEsc(d.bssid || '')}', '${_evtEsc(who)}')"`;
  } else if (isForm) {
    clickAttr = `style="display:flex; gap:0.75rem; align-items:flex-start; padding:0.7rem 0.85rem; border:1px solid var(--border-color); border-left:4px solid ${meta.color}; border-radius:8px; background:rgba(255,255,255,0.03); cursor:pointer;" onclick="openFormSubmitModalFromEvent(${Number(evt.id) || 0}, '${_evtEsc(evt.token || '')}', ${evt.user_id != null ? Number(evt.user_id) : 'null'}, '${_evtEsc(who)}')"`;
  }

  return `
    <div ${clickAttr}>
      <i class="fa-solid ${displayIcon}" style="color:${meta.color}; margin-top:0.15rem;"></i>
      <div style="flex:1; min-width:0;">
        <div style="display:flex; justify-content:space-between; gap:0.5rem; align-items:center;">
          <span style="font-weight:600; color:#fff; font-size:0.9rem;">${displayName} ${tags.join(' ')}</span>
          <span style="font-size:0.74rem; color:var(--text-sub); white-space:nowrap;">${_evtEsc(evt.timestamp || '')}</span>
        </div>
        <div style="font-size:0.8rem; color:var(--text-muted); margin-top:0.15rem;">👤 ${_evtEsc(who)}</div>
        ${sub.length ? `<div style="font-size:0.74rem; color:var(--text-sub); margin-top:0.2rem; word-break:break-all;">${sub.join(' · ')}</div>` : ''}
      </div>
    </div>`;
}

function _formatBytes(bytes) {
  const b = Number(bytes) || 0;
  if (b < 1024) return `${b} B`;
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`;
  return `${(b / (1024 * 1024)).toFixed(2)} MB`;
}

function renderWifiProLogRow(pro) {
  const _d = new Date(pro.timestamp);
  const _p = (n) => String(n).padStart(2, '0');
  const timeStr = isNaN(_d.getTime())
    ? _evtEsc(pro.timestamp || '')
    : `${_d.getFullYear()}-${_p(_d.getMonth() + 1)}-${_p(_d.getDate())} ${_p(_d.getHours())}:${_p(_d.getMinutes())}:${_p(_d.getSeconds())}`;

  const who = pro.user_name || pro.user_email || (pro.user_id ? `user #${pro.user_id}` : '미식별 단말');
  const dnsList = Array.isArray(pro.dns_queries) ? pro.dns_queries : [];
  const dnsChips = dnsList.length
    ? dnsList.map(q => `<span style="display:inline-block; font-size:0.72rem; padding:2px 7px; border-radius:6px; background:rgba(56,189,248,0.12); color:#7dd3fc; border:1px solid rgba(56,189,248,0.28); font-family:monospace;">${_evtEsc(q)}</span>`).join(' ')
    : `<span style="font-size:0.74rem; color:var(--text-sub);">수집된 DNS 쿼리 없음</span>`;

  const metaParts = [];
  if (pro.mac_or_serial) metaParts.push(`MAC: ${_evtEsc(pro.mac_or_serial)}`);
  if (pro.ip) metaParts.push(`할당 IP: ${_evtEsc(pro.ip)}`);
  if (pro.hostname) metaParts.push(`호스트명: ${_evtEsc(pro.hostname)}`);
  if (pro.ssid) metaParts.push(`SSID: ${_evtEsc(pro.ssid)}`);
  if (pro.bssid) metaParts.push(`BSSID: ${_evtEsc(pro.bssid)}`);

  return `
    <div style="display:flex; gap:0.75rem; align-items:flex-start; padding:0.8rem 0.95rem; border:1px solid var(--border-color); border-left:4px solid #38bdf8; border-radius:8px; background:rgba(255,255,255,0.03);">
      <i class="fa-solid fa-satellite-dish" style="color:#38bdf8; margin-top:0.2rem;"></i>
      <div style="flex:1; min-width:0;">
        <div style="display:flex; justify-content:space-between; gap:0.5rem; align-items:center; flex-wrap:wrap;">
          <div style="display:flex; align-items:center; gap:0.45rem; flex-wrap:wrap;">
            <span style="font-weight:700; color:#fff; font-size:0.9rem;">Wi-Fi Pro 트래픽 갱신</span>
            <span style="font-size:0.72rem; padding:1px 7px; border-radius:6px; background:rgba(16,185,129,0.15); color:#34d399;">⏱ ${Number(pro.connected_seconds || 0).toFixed(1)}s</span>
            <span style="font-size:0.72rem; padding:1px 7px; border-radius:6px; background:rgba(99,102,241,0.18); color:#a5b4fc;">📦 ${Number(pro.packets || 0).toLocaleString()} pkts</span>
            <span style="font-size:0.72rem; padding:1px 7px; border-radius:6px; background:rgba(245,158,11,0.16); color:#fbbf24;">📊 ${_formatBytes(pro.bytes)}</span>
          </div>
          <span style="font-size:0.74rem; color:var(--text-sub); white-space:nowrap;">${timeStr}</span>
        </div>
        <div style="font-size:0.8rem; color:var(--text-muted); margin-top:0.2rem;">👤 ${_evtEsc(who)}</div>
        ${metaParts.length ? `<div style="font-size:0.75rem; color:var(--text-sub); margin-top:0.2rem; word-break:break-all;">${metaParts.join(' · ')}</div>` : ''}
        <div style="margin-top:0.45rem; display:flex; align-items:center; gap:0.35rem; flex-wrap:wrap;">
          <span style="font-size:0.73rem; color:var(--text-sub); font-weight:600; margin-right:0.2rem;"><i class="fa-solid fa-globe"></i> DNS (${dnsList.length}):</span>
          ${dnsChips}
        </div>
      </div>
    </div>`;
}

async function openWifiProModalFromEvent(eventId, userId, macOrSerial, ssid, bssid, whoLabel) {
  const modal = document.getElementById('eventLogModal');
  if (!modal) return;
  const titleParts = ['📡 Wi-Fi Pro 단말 상세 트래픽/DNS 로그'];
  if (ssid) titleParts.push(`(${ssid})`);
  document.getElementById('eventLogModalTitle').textContent = titleParts.join(' ');

  const subParts = [];
  if (whoLabel) subParts.push(`대상: ${whoLabel}`);
  if (macOrSerial) subParts.push(`MAC: ${macOrSerial}`);
  if (bssid) subParts.push(`BSSID: ${bssid}`);
  document.getElementById('eventLogModalSub').textContent = subParts.join(' · ') || '수신된 Wi-Fi Pro 세션 및 DNS 질의 내역';

  const body = document.getElementById('eventLogModalBody');
  body.innerHTML = `<div style="padding:1.5rem; text-align:center; color:var(--text-sub);">Wi-Fi Pro 상세 로그를 불러오는 중...</div>`;
  modal.classList.add('open');

  try {
    // 1순위: 단말 MAC 주소 기준 조회 -> 없으면 BSSID/SSID 또는 user_id 기준 조회 -> 그래도 없으면 전체 최신 로그 폴백
    const queries = [];
    if (macOrSerial) {
      queries.push(new URLSearchParams({ mac_or_serial: macOrSerial, include_simulation: 'true', limit: '100' }));
    }
    if (bssid || ssid) {
      const q = new URLSearchParams({ include_simulation: 'true', limit: '100' });
      if (bssid) q.set('bssid', bssid);
      if (ssid) q.set('ssid', ssid);
      queries.push(q);
    }
    if (userId != null) {
      queries.push(new URLSearchParams({ user_id: String(userId), include_simulation: 'true', limit: '100' }));
    }
    queries.push(new URLSearchParams({ include_simulation: 'true', limit: '100' }));

    let logs = [];
    for (const qs of queries) {
      const res = await fetch(`${API_BASE}/track/wifi-pro?${qs.toString()}`);
      if (res.ok) {
        const data = await res.json();
        if (Array.isArray(data) && data.length > 0) {
          logs = data;
          break;
        }
      }
    }

    if (!logs.length) {
      body.innerHTML = `<div style="padding:1.5rem; text-align:center; color:var(--text-sub);">수신된 Wi-Fi Pro 상세 트래픽/DNS 로그가 아직 없습니다.</div>`;
      return;
    }
    body.innerHTML = logs.map(renderWifiProLogRow).join('');
  } catch (err) {
    console.error('Failed to load Wi-Fi Pro logs:', err);
    body.innerHTML = `<div style="padding:1.5rem; text-align:center; color:var(--danger);">Wi-Fi Pro 로그를 불러오지 못했습니다.</div>`;
  }
}
window.openWifiProModalFromEvent = openWifiProModalFromEvent;

function renderFormSubmitLogRow(item) {
  const _d = new Date(item.timestamp);
  const _p = (n) => String(n).padStart(2, '0');
  const timeStr = isNaN(_d.getTime())
    ? _evtEsc(item.timestamp || '')
    : `${_d.getFullYear()}-${_p(_d.getMonth() + 1)}-${_p(_d.getDate())} ${_p(_d.getHours())}:${_p(_d.getMinutes())}:${_p(_d.getSeconds())}`;

  const who = item.user_name || item.user_email || (item.user_id ? `user #${item.user_id}` : '미식별 사용자');
  const submittedEmail = item.submitted_email_or_id || item.user_email || '(미입력)';
  const maskedPw = item.masked_password || '(미입력)';
  const extraObj = (item.form_fields && typeof item.form_fields === 'object') ? item.form_fields : {};
  const extraEntries = Object.entries(extraObj).filter(([, v]) => v !== null && v !== undefined && String(v).trim() !== '');

  const extraChips = extraEntries.length
    ? `<div style="margin-top:0.45rem; display:flex; align-items:center; gap:0.35rem; flex-wrap:wrap;">
        <span style="font-size:0.73rem; color:var(--text-sub); font-weight:600;">기타 입력값:</span>
        ${extraEntries.map(([k, v]) => `<span style="display:inline-block; font-size:0.72rem; padding:2px 7px; border-radius:6px; background:rgba(148,163,184,0.14); color:#e2e8f0; border:1px solid rgba(148,163,184,0.28); font-family:monospace;">${_evtEsc(k)}=${_evtEsc(v)}</span>`).join(' ')}
      </div>`
    : '';

  const metaParts = [];
  if (item.ip_address) metaParts.push(`IP: ${_evtEsc(item.ip_address)}`);
  if (item.token) metaParts.push(`Token: ${_evtEsc(item.token)}`);
  if (item.detection_method) metaParts.push(`탐지: ${_evtEsc(item.detection_method)}`);

  return `
    <div style="display:flex; gap:0.75rem; align-items:flex-start; padding:0.8rem 0.95rem; border:1px solid var(--border-color); border-left:4px solid #f87171; border-radius:8px; background:rgba(255,255,255,0.03);">
      <i class="fa-solid fa-key" style="color:#f87171; margin-top:0.2rem;"></i>
      <div style="flex:1; min-width:0;">
        <div style="display:flex; justify-content:space-between; gap:0.5rem; align-items:center; flex-wrap:wrap;">
          <div style="display:flex; align-items:center; gap:0.45rem; flex-wrap:wrap;">
            <span style="font-weight:700; color:#fff; font-size:0.9rem;">폼 입력 데이터</span>
            ${item.is_simulation ? '<span style="font-size:0.68rem; padding:1px 6px; border-radius:6px; background:rgba(148,163,184,0.2); color:#cbd5e1;">SIM</span>' : ''}
          </div>
          <span style="font-size:0.74rem; color:var(--text-sub); white-space:nowrap;">${timeStr}</span>
        </div>
        <div style="font-size:0.8rem; color:var(--text-muted); margin-top:0.2rem;">👤 대상자: ${_evtEsc(who)}</div>
        <div style="margin-top:0.45rem; display:grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap:0.45rem;">
          <div style="padding:0.45rem 0.65rem; border-radius:6px; background:rgba(15,23,42,0.55); border:1px solid rgba(255,255,255,0.07);">
            <div style="font-size:0.7rem; color:var(--text-sub);">입력 이메일 / 아이디 (원본)</div>
            <div style="font-size:0.84rem; font-weight:600; color:#38bdf8; font-family:monospace; word-break:break-all; margin-top:2px;">${_evtEsc(submittedEmail)}</div>
          </div>
          <div style="padding:0.45rem 0.65rem; border-radius:6px; background:rgba(15,23,42,0.55); border:1px solid rgba(255,255,255,0.07);">
            <div style="font-size:0.7rem; color:var(--text-sub);">입력 패스워드 (일부 마스킹)</div>
            <div style="font-size:0.84rem; font-weight:600; color:#f87171; font-family:monospace; word-break:break-all; margin-top:2px;">${_evtEsc(maskedPw)}</div>
          </div>
        </div>
        ${extraChips}
        ${metaParts.length ? `<div style="font-size:0.73rem; color:var(--text-sub); margin-top:0.4rem; word-break:break-all;">${metaParts.join(' · ')}</div>` : ''}
      </div>
    </div>`;
}

async function openFormSubmitModalFromEvent(eventId, token, userId, whoLabel) {
  const modal = document.getElementById('eventLogModal');
  if (!modal) return;
  document.getElementById('eventLogModalTitle').textContent = '🔑 폼 전송 입력 데이터 상세 로그';

  const subParts = [];
  if (whoLabel) subParts.push(`대상: ${whoLabel}`);
  if (token) subParts.push(`토큰: ${token}`);
  document.getElementById('eventLogModalSub').textContent = subParts.join(' · ') || '폼을 통해 제출된 계정(원본) 및 패스워드(일부 마스킹) 내역';

  const body = document.getElementById('eventLogModalBody');
  body.innerHTML = `<div style="padding:1.5rem; text-align:center; color:var(--text-sub);">폼 입력 상세 로그를 불러오는 중...</div>`;
  modal.classList.add('open');

  try {
    const queries = [];
    if (token && userId != null) {
      queries.push(new URLSearchParams({ token: token, user_id: String(userId), include_simulation: 'true', limit: '100' }));
    }
    if (token) {
      queries.push(new URLSearchParams({ token: token, include_simulation: 'true', limit: '100' }));
    }
    if (userId != null) {
      queries.push(new URLSearchParams({ user_id: String(userId), include_simulation: 'true', limit: '100' }));
    }
    queries.push(new URLSearchParams({ include_simulation: 'true', limit: '100' }));

    let logs = [];
    for (const qs of queries) {
      const res = await fetch(`${API_BASE}/track/submit-logs?${qs.toString()}`);
      if (res.ok) {
        const data = await res.json();
        if (Array.isArray(data) && data.length > 0) {
          logs = data;
          break;
        }
      }
    }

    if (!logs.length) {
      body.innerHTML = `<div style="padding:1.5rem; text-align:center; color:var(--text-sub);">수신된 폼 입력 상세 데이터가 아직 없습니다.</div>`;
      return;
    }
    body.innerHTML = logs.map(renderFormSubmitLogRow).join('');
  } catch (err) {
    console.error('Failed to load form submit logs:', err);
    body.innerHTML = `<div style="padding:1.5rem; text-align:center; color:var(--danger);">폼 입력 상세 데이터를 불러오지 못했습니다.</div>`;
  }
}
window.openFormSubmitModalFromEvent = openFormSubmitModalFromEvent;

async function openEventLogModal(title, params, subtitle) {
  const modal = document.getElementById('eventLogModal');
  if (!modal) return;
  document.getElementById('eventLogModalTitle').textContent = title || '관련 이벤트 로그';
  document.getElementById('eventLogModalSub').textContent = subtitle || '';
  const body = document.getElementById('eventLogModalBody');
  body.innerHTML = `<div style="padding:1.5rem; text-align:center; color:var(--text-sub);">불러오는 중...</div>`;
  modal.classList.add('open');

  const qs = new URLSearchParams({ include_simulation: 'true', limit: '200' });
  Object.entries(params || {}).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') qs.set(k, v); });

  try {
    const res = await fetch(`${API_BASE}/stats/events?${qs.toString()}`);
    if (!res.ok) throw new Error('fetch failed');
    const events = await res.json();
    if (!events.length) {
      body.innerHTML = `<div style="padding:1.5rem; text-align:center; color:var(--text-sub);">관련 이벤트가 아직 없습니다.</div>`;
      return;
    }
    body.innerHTML = events.map(renderEventLogRow).join('');
  } catch (err) {
    console.error('Failed to load event log:', err);
    body.innerHTML = `<div style="padding:1.5rem; text-align:center; color:var(--danger);">이벤트를 불러오지 못했습니다.</div>`;
  }
}

function closeEventLogModal() {
  const modal = document.getElementById('eventLogModal');
  if (modal) modal.classList.remove('open');
}

window.openEventLogModal = openEventLogModal;
window.closeEventLogModal = closeEventLogModal;

/* =========================================================================
   12. NFC Digital Business Card Management
   ========================================================================= */

let _nfcCardsCache = [];
let _selectedNfcCard = null;
let _nfcPreviewMode = 'mobile'; // 'mobile' | 'desktop'
let _nfcEquipmentsCache = [];

async function initNfcCardManager() {
  await loadNfcCards();
  await loadNfcTagEvents();
}
window.initNfcCardManager = initNfcCardManager;

async function loadNfcCards(selectCardId) {
  const sel = document.getElementById('nfcCardSelector');
  if (!sel) return;

  try {
    const res = await fetch(`${API_BASE}/nfc/cards`);
    if (!res.ok) throw new Error('Failed to load cards');
    _nfcCardsCache = await res.json();

    if (_nfcCardsCache.length === 0) {
      sel.innerHTML = `<option value="">등록된 NFC 명함이 없습니다 (새 명함 생성 필요)</option>`;
      openNewNfcCardMode();
      return;
    }

    sel.innerHTML = _nfcCardsCache.map(c => `
      <option value="${c.id}">${_evtEsc(c.card_title || c.name)} (${_evtEsc(c.name)} - ${_evtEsc(c.company || 'RansomGuard')})</option>
    `).join('');

    const targetId = selectCardId || (_selectedNfcCard ? _selectedNfcCard.id : _nfcCardsCache[0].id);
    sel.value = targetId;
    onNfcCardSelected(targetId);
  } catch (err) {
    console.error('Failed to load NFC cards:', err);
    if (sel) sel.innerHTML = `<option value="">명함 목록 로드 실패</option>`;
  }
}
window.loadNfcCards = loadNfcCards;

function onNfcCardSelected(cardId) {
  const idNum = parseInt(cardId, 10);
  _selectedNfcCard = _nfcCardsCache.find(c => c.id === idNum) || null;
  const btnDel = document.getElementById('btnDeleteNfcCard');

  if (!_selectedNfcCard) {
    if (btnDel) btnDel.style.display = 'none';
    return;
  }

  if (btnDel) btnDel.style.display = 'inline-flex';

  document.getElementById('editorFormTitle').textContent = `명함 정보 수정: ${_selectedNfcCard.name}`;
  document.getElementById('editorTokenBadge').textContent = `토큰: ${_selectedNfcCard.device_token || '-'}`;

  // Fill Form Fields
  document.getElementById('inpCardTitle').value = _selectedNfcCard.card_title || '';
  document.getElementById('inpName').value = _selectedNfcCard.name || '';
  document.getElementById('inpEnglishName').value = _selectedNfcCard.english_name || '';
  document.getElementById('inpCompany').value = _selectedNfcCard.company || '';
  document.getElementById('inpDepartment').value = _selectedNfcCard.department || '';
  document.getElementById('inpPosition').value = _selectedNfcCard.position || '';
  document.getElementById('inpPhone').value = _selectedNfcCard.phone || '';
  document.getElementById('inpEmail').value = _selectedNfcCard.email || '';
  document.getElementById('inpAddress').value = _selectedNfcCard.address || '';
  document.getElementById('inpPhotoUrl').value = _selectedNfcCard.photo_url || '';
  document.getElementById('inpBio').value = _selectedNfcCard.bio || '';
  document.getElementById('inpThemeColor').value = _selectedNfcCard.theme_color || '#38bdf8';

  // Tagging URLs & Buttons
  const tagUrl = _selectedNfcCard.tag_url || `${window.location.origin}/card/${_selectedNfcCard.device_token}`;
  const displayEl = document.getElementById('nfcTagUrlDisplay');
  if (displayEl) {
    displayEl.textContent = tagUrl;
    displayEl.title = tagUrl;
  }
  const btnOpen = document.getElementById('btnOpenNfcCardTab');
  if (btnOpen) btnOpen.href = tagUrl;
  const btnVcard = document.getElementById('btnDownloadVcard');
  if (btnVcard) btnVcard.href = `${window.location.origin}/card/${_selectedNfcCard.device_token}/vcard`;

  // Render Dynamic Links
  renderLinkRows(_selectedNfcCard.custom_links || []);

  // Update Live Preview
  updatePreviewFromForm();
}
window.onNfcCardSelected = onNfcCardSelected;

function openNewNfcCardMode() {
  _selectedNfcCard = null;
  const sel = document.getElementById('nfcCardSelector');
  if (sel) sel.value = '';
  const btnDel = document.getElementById('btnDeleteNfcCard');
  if (btnDel) btnDel.style.display = 'none';

  document.getElementById('editorFormTitle').textContent = '신규 NFC 디지털 명함 생성';
  document.getElementById('editorTokenBadge').textContent = '토큰: 자동 생성 예정';

  document.getElementById('inpCardTitle').value = '대표 디지털 명함';
  document.getElementById('inpName').value = '홍길동';
  document.getElementById('inpEnglishName').value = 'Gildong Hong';
  document.getElementById('inpCompany').value = 'RansomGuard';
  document.getElementById('inpDepartment').value = '사이버보안대응팀';
  document.getElementById('inpPosition').value = '수석 보안 연구원';
  document.getElementById('inpPhone').value = '010-1234-5678';
  document.getElementById('inpEmail').value = 'gildong.hong@ransomguard.io';
  document.getElementById('inpAddress').value = '서울특별시 강남구 테헤란로 123 15층';
  document.getElementById('inpPhotoUrl').value = '';
  document.getElementById('inpBio').value = '보안 인식 혁신과 능동형 위협 대응을 선도합니다.';
  document.getElementById('inpThemeColor').value = '#38bdf8';

  const defaultLinks = [
    { label: '회사 웹사이트', icon: 'fa-solid fa-globe', url: window.location.origin },
    { label: 'GitHub', icon: 'fa-brands fa-github', url: 'https://github.com' }
  ];
  renderLinkRows(defaultLinks);

  const displayEl = document.getElementById('nfcTagUrlDisplay');
  if (displayEl) displayEl.textContent = '저장 후 자동 발급됩니다';
  const btnOpen = document.getElementById('btnOpenNfcCardTab');
  if (btnOpen) btnOpen.href = '#';
  const btnVcard = document.getElementById('btnDownloadVcard');
  if (btnVcard) btnVcard.href = '#';

  updatePreviewFromForm();
}
window.openNewNfcCardMode = openNewNfcCardMode;

function renderLinkRows(links) {
  const container = document.getElementById('linksListContainer');
  if (!container) return;
  container.innerHTML = '';
  (links || []).forEach(l => {
    addNewLinkRow(l.label, l.icon, l.url);
  });
}

function addNewLinkRow(label = '', icon = 'fa-solid fa-link', url = '') {
  const container = document.getElementById('linksListContainer');
  if (!container) return;

  const row = document.createElement('div');
  row.className = 'link-edit-row';
  row.style.cssText = 'display: flex; gap: 0.45rem; align-items: center; background: rgba(0,0,0,0.25); border: 1px solid var(--border-color); padding: 0.45rem; border-radius: 8px;';
  row.innerHTML = `
    <select class="form-control form-control-sm link-icon-select" style="width: 110px; font-size: 0.75rem; padding: 0.3rem;" onchange="updatePreviewFromForm()">
      <option value="fa-solid fa-globe" ${icon === 'fa-solid fa-globe' ? 'selected' : ''}>🌐 웹사이트</option>
      <option value="fa-brands fa-github" ${icon === 'fa-brands fa-github' ? 'selected' : ''}>🐙 GitHub</option>
      <option value="fa-brands fa-linkedin" ${icon === 'fa-brands fa-linkedin' ? 'selected' : ''}>💼 LinkedIn</option>
      <option value="fa-solid fa-rss" ${icon === 'fa-solid fa-rss' ? 'selected' : ''}>📝 블로그</option>
      <option value="fa-brands fa-x-twitter" ${icon === 'fa-brands fa-x-twitter' ? 'selected' : ''}>🐦 X (트위터)</option>
      <option value="fa-solid fa-paperclip" ${icon === 'fa-solid fa-paperclip' ? 'selected' : ''}>📎 포트폴리오</option>
      <option value="fa-solid fa-link" ${icon === 'fa-solid fa-link' ? 'selected' : ''}>🔗 링크</option>
    </select>
    <input type="text" class="form-control form-control-sm link-label-input" placeholder="라벨 (예: GitHub)" value="${_evtEsc(label)}" style="width: 120px; font-size: 0.78rem;" oninput="updatePreviewFromForm()">
    <input type="url" class="form-control form-control-sm link-url-input" placeholder="실제 URL (https://...)" value="${_evtEsc(url)}" style="flex: 1; font-size: 0.78rem;" oninput="updatePreviewFromForm()">
    <button type="button" class="btn btn-secondary btn-sm" style="color: var(--danger); padding: 0.3rem 0.55rem;" onclick="removeLinkRow(this)" title="링크 삭제">
      <i class="fa-solid fa-xmark"></i>
    </button>
  `;
  container.appendChild(row);
  updatePreviewFromForm();
}
window.addNewLinkRow = addNewLinkRow;

function addPresetLink(label, icon, url) {
  addNewLinkRow(label, icon, url);
}
window.addPresetLink = addPresetLink;

function removeLinkRow(btn) {
  const row = btn.closest('.link-edit-row');
  if (row) {
    row.remove();
    updatePreviewFromForm();
  }
}
window.removeLinkRow = removeLinkRow;

function collectLinksFromForm() {
  const container = document.getElementById('linksListContainer');
  if (!container) return [];
  const rows = container.querySelectorAll('.link-edit-row');
  const result = [];
  rows.forEach(r => {
    const icon = r.querySelector('.link-icon-select').value;
    const label = r.querySelector('.link-label-input').value.trim();
    const url = r.querySelector('.link-url-input').value.trim();
    if (label || url) {
      result.push({ label: label || '링크', icon: icon || 'fa-solid fa-link', url: url || '#' });
    }
  });
  return result;
}

function setThemePreset(color) {
  const el = document.getElementById('inpThemeColor');
  if (el) {
    el.value = color;
    updatePreviewFromForm();
  }
}
window.setThemePreset = setThemePreset;

function setPresetPhoto() {
  const el = document.getElementById('inpPhotoUrl');
  if (el) {
    el.value = 'https://images.unsplash.com/photo-1534528741775-53994a69daeb?auto=format&fit=crop&w=800&q=80';
    updatePreviewFromForm();
  }
}
window.setPresetPhoto = setPresetPhoto;

function setPreviewMode(mode) {
  _nfcPreviewMode = mode;
  const btnMob = document.getElementById('btnModeMobile');
  const btnDesk = document.getElementById('btnModeDesktop');
  const resText = document.getElementById('previewResolutionText');

  if (mode === 'mobile') {
    if (btnMob) { btnMob.style.background = 'var(--primary)'; btnMob.style.color = '#fff'; }
    if (btnDesk) { btnDesk.style.background = 'transparent'; btnDesk.style.color = 'var(--text-sub)'; }
    if (resText) resText.textContent = '스마트폰 뷰 (약 380px 너비)';
  } else {
    if (btnDesk) { btnDesk.style.background = 'var(--primary)'; btnDesk.style.color = '#fff'; }
    if (btnMob) { btnMob.style.background = 'transparent'; btnMob.style.color = 'var(--text-sub)'; }
    if (resText) resText.textContent = '일반 명함 가로형 뷰 (약 680px 너비)';
  }
  updatePreviewFromForm();
}
window.setPreviewMode = setPreviewMode;

function updatePreviewFromForm() {
  const name = (document.getElementById('inpName')?.value || '홍길동').trim();
  const english_name = (document.getElementById('inpEnglishName')?.value || '').trim();
  const company = (document.getElementById('inpCompany')?.value || 'RansomGuard').trim();
  const department = (document.getElementById('inpDepartment')?.value || '').trim();
  const position = (document.getElementById('inpPosition')?.value || '보안 연구원').trim();
  const phone = (document.getElementById('inpPhone')?.value || '').trim();
  const email = (document.getElementById('inpEmail')?.value || '').trim();
  const address = (document.getElementById('inpAddress')?.value || '').trim();
  const photo_url = (document.getElementById('inpPhotoUrl')?.value || '').trim();
  const bio = (document.getElementById('inpBio')?.value || '').trim();
  const theme_color = document.getElementById('inpThemeColor')?.value || '#38bdf8';
  const custom_links = collectLinksFromForm();

  renderCardPreview({
    name, english_name, company, department, position,
    phone, email, address, photo_url, bio, theme_color, custom_links
  });
}
window.updatePreviewFromForm = updatePreviewFromForm;

function renderCardPreview(data) {
  const target = document.getElementById('previewCardTarget');
  if (!target) return;

  const accent = data.theme_color || '#38bdf8';
  const isMobile = _nfcPreviewMode === 'mobile';

  // Links HTML: URL 전체가 아닌 icon 또는 label만 띄움!
  const linksHtml = (data.custom_links && data.custom_links.length > 0) ? `
    <div style="display: flex; flex-wrap: wrap; gap: 0.45rem; padding-top: 0.75rem; border-top: 1px dashed rgba(255,255,255,0.1);">
      ${data.custom_links.map(l => `
        <a href="${_evtEsc(l.url || '#')}" target="_blank" style="background: rgba(255, 255, 255, 0.04); border: 1px solid rgba(255, 255, 255, 0.1); color: #d4d4d8; padding: 0.35rem 0.65rem; border-radius: 8px; font-size: 0.76rem; font-weight: 500; text-decoration: none; display: inline-flex; align-items: center; gap: 0.4rem;">
          <i class="${_evtEsc(l.icon || 'fa-solid fa-link')}" style="color: ${accent};"></i>
          <span>${_evtEsc(l.label || '링크')}</span>
          <i class="fa-solid fa-arrow-up-right-from-square" style="font-size: 0.6rem; color: #71717a;"></i>
        </a>
      `).join('')}
    </div>
  ` : '';

  if (isMobile) {
    // -------------------------------------------------------------
    // MOBILE VIEW:
    // 상단 사진(블로그 헤더같이 width는 full, 높이는 적당히) + 아래에 정보 및 링크(icon/label만)
    // -------------------------------------------------------------
    target.style.maxWidth = '380px';
    target.style.margin = '0 auto';
    target.innerHTML = `
      <div style="width: 100%; border-radius: 18px; overflow: hidden; background: #111114; border: 1px solid rgba(255,255,255,0.1); box-shadow: 0 20px 40px rgba(0,0,0,0.8); display: flex; flex-direction: column;">
        <!-- Mobile Top Photo Banner (width: full, height: moderate) -->
        <div style="width: 100%; height: 180px; position: relative; background: #0c0c0e; overflow: hidden;">
          ${data.photo_url ? `
            <img src="${_evtEsc(data.photo_url)}" alt="${_evtEsc(data.name)}" style="width: 100%; height: 100%; object-fit: cover; object-position: center 25%;">
          ` : `
            <div style="width: 100%; height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; background: linear-gradient(145deg, #181820, #0c0c0e); color: #71717a;">
              <i class="fa-solid fa-user-tie" style="font-size: 3rem; color: rgba(255,255,255,0.15); margin-bottom: 0.35rem;"></i>
              <span style="font-size: 0.75rem; color: #a1a1aa; letter-spacing: 0.05em;">${_evtEsc(data.company)}</span>
            </div>
          `}
          <div style="position: absolute; inset: 0; background: linear-gradient(to bottom, transparent 40%, rgba(17, 17, 20, 0.95) 100%);"></div>
          <div style="position: absolute; top: 0.75rem; right: 0.75rem; display: inline-flex; align-items: center; gap: 0.3rem; font-size: 0.68rem; font-weight: 600; color: #fff; background: rgba(0,0,0,0.6); backdrop-filter: blur(6px); padding: 0.2rem 0.5rem; border-radius: 6px; border: 1px solid rgba(255,255,255,0.15);">
            <i class="fa-solid fa-rss" style="color: ${accent};"></i> NFC
          </div>
        </div>

        <!-- Mobile Body Content -->
        <div style="padding: 1.25rem 1.25rem 1.5rem; display: flex; flex-direction: column; gap: 1rem;">
          <div>
            <div style="font-size: 0.75rem; font-weight: 700; letter-spacing: 0.1em; color: #71717a; text-transform: uppercase; margin-bottom: 0.35rem; display: flex; align-items: center; gap: 0.35rem;">
              <span style="width: 5px; height: 5px; border-radius: 50%; background: ${accent};"></span>
              ${_evtEsc(data.company)}
            </div>
            <div style="display: flex; align-items: baseline; gap: 0.5rem; flex-wrap: wrap;">
              <h2 style="font-size: 1.5rem; font-weight: 700; color: #fff; margin: 0; letter-spacing: -0.02em;">${_evtEsc(data.name)}</h2>
              ${data.english_name ? `<span style="font-size: 0.8rem; color: #71717a; text-transform: uppercase;">${_evtEsc(data.english_name)}</span>` : ''}
            </div>
            ${data.position ? `
              <div style="display: inline-flex; align-items: center; margin-top: 0.35rem; font-size: 0.84rem; font-weight: 600; color: ${accent};">
                ${_evtEsc(data.position)}
              </div>` : ''}
            ${data.department ? `<div style="font-size: 0.8rem; color: #a1a1aa; margin-top: 0.15rem;">${_evtEsc(data.department)}</div>` : ''}
            ${data.bio ? `<p style="font-size: 0.8rem; color: #a1a1aa; line-height: 1.45; margin: 0.5rem 0 0; font-style: italic; border-left: 2px solid rgba(255,255,255,0.1); padding-left: 0.5rem;">"${_evtEsc(data.bio)}"</p>` : ''}
          </div>

          <!-- Contact items -->
          <div style="display: flex; flex-direction: column; gap: 0.4rem; font-size: 0.8rem;">
            ${data.phone ? `<div style="display: flex; align-items: center; gap: 0.5rem; color: #d4d4d8;"><i class="fa-solid fa-phone" style="width: 14px; color: ${accent};"></i><span>${_evtEsc(data.phone)}</span></div>` : ''}
            ${data.email ? `<div style="display: flex; align-items: center; gap: 0.5rem; color: #d4d4d8;"><i class="fa-solid fa-envelope" style="width: 14px; color: ${accent};"></i><span>${_evtEsc(data.email)}</span></div>` : ''}
            ${data.address ? `<div style="display: flex; align-items: center; gap: 0.5rem; color: #a1a1aa;"><i class="fa-solid fa-location-dot" style="width: 14px; color: #71717a;"></i><span>${_evtEsc(data.address)}</span></div>` : ''}
          </div>

          ${linksHtml}
        </div>
      </div>
    `;
  } else {
    // -------------------------------------------------------------
    // DESKTOP VIEW:
    // 일반적인 명함과 완전 같은 형식 (가로 황금비율, 좌측 인물사진, 우측 정보 및 링크)
    // -------------------------------------------------------------
    target.style.maxWidth = '640px';
    target.style.margin = '0 auto';
    target.innerHTML = `
      <div style="width: 100%; min-height: 350px; border-radius: 18px; overflow: hidden; background: #111114; border: 1px solid rgba(255,255,255,0.1); box-shadow: 0 25px 50px rgba(0,0,0,0.85); display: flex; flex-direction: row;">
        <!-- Desktop Left Photo Section -->
        <div style="width: 240px; position: relative; background: #0c0c0e; border-right: 1px solid rgba(255,255,255,0.08); flex-shrink: 0; overflow: hidden;">
          ${data.photo_url ? `
            <img src="${_evtEsc(data.photo_url)}" alt="${_evtEsc(data.name)}" style="width: 100%; height: 100%; object-fit: cover; object-position: center 20%; display: block;">
          ` : `
            <div style="width: 100%; height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; background: linear-gradient(145deg, #181820, #0c0c0e); color: #71717a;">
              <i class="fa-solid fa-user-tie" style="font-size: 3.5rem; color: rgba(255,255,255,0.15); margin-bottom: 0.5rem;"></i>
              <span style="font-size: 0.78rem; color: #a1a1aa;">${_evtEsc(data.name)}</span>
            </div>
          `}
          <div style="position: absolute; bottom: 0; left: 0; right: 0; padding: 1rem; background: linear-gradient(to top, rgba(9, 9, 11, 0.85) 0%, transparent 100%); display: flex; align-items: center; justify-content: space-between;">
            <div style="display: inline-flex; align-items: center; gap: 0.35rem; font-size: 0.7rem; font-weight: 600; color: #e4e4e7; background: rgba(0,0,0,0.6); backdrop-filter: blur(6px); padding: 0.2rem 0.55rem; border-radius: 6px; border: 1px solid rgba(255,255,255,0.12);">
              <i class="fa-solid fa-rss" style="color: ${accent}; font-size: 0.72rem;"></i> NFC Card
            </div>
          </div>
        </div>

        <!-- Desktop Right Content Section (Classic Business Card Layout) -->
        <div style="flex: 1; padding: 1.75rem 1.75rem 1.5rem; display: flex; flex-direction: column; justify-content: space-between;">
          <!-- Top: Company Brand & vCard -->
          <div style="display: flex; justify-content: space-between; align-items: flex-start;">
            <div style="font-size: 0.8rem; font-weight: 700; letter-spacing: 0.12em; color: #71717a; text-transform: uppercase; display: flex; align-items: center; gap: 0.4rem;">
              <span style="width: 6px; height: 6px; border-radius: 50%; background: ${accent};"></span>
              ${_evtEsc(data.company)}
            </div>
            <span style="font-size: 0.72rem; color: var(--text-muted); background: rgba(255,255,255,0.04); border: 1px solid rgba(255,255,255,0.08); padding: 0.25rem 0.55rem; border-radius: 6px;">
              <i class="fa-solid fa-address-card" style="color:${accent};"></i> vCard
            </span>
          </div>

          <!-- Middle: Name, Position, Department -->
          <div style="margin: 1rem 0;">
            <div style="display: flex; align-items: baseline; gap: 0.6rem; flex-wrap: wrap;">
              <h2 style="font-size: 1.65rem; font-weight: 700; color: #fff; margin: 0; letter-spacing: -0.02em;">${_evtEsc(data.name)}</h2>
              ${data.english_name ? `<span style="font-size: 0.82rem; color: #71717a; text-transform: uppercase; letter-spacing: 0.05em;">${_evtEsc(data.english_name)}</span>` : ''}
            </div>
            ${data.position ? `<div style="font-size: 0.88rem; font-weight: 600; color: ${accent}; margin-top: 0.3rem;">${_evtEsc(data.position)}</div>` : ''}
            ${data.department ? `<div style="font-size: 0.82rem; color: #a1a1aa; margin-top: 0.15rem;">${_evtEsc(data.department)}</div>` : ''}
            ${data.bio ? `<p style="font-size: 0.78rem; color: #a1a1aa; line-height: 1.45; margin-top: 0.45rem; font-style: italic; border-left: 2px solid rgba(255,255,255,0.1); padding-left: 0.5rem;">"${_evtEsc(data.bio)}"</p>` : ''}
          </div>

          <!-- Bottom: Contacts & Links -->
          <div>
            <div style="display: flex; flex-direction: column; gap: 0.35rem; font-size: 0.78rem; margin-bottom: 0.65rem;">
              ${data.phone ? `<div style="display: flex; align-items: center; gap: 0.5rem; color: #d4d4d8;"><i class="fa-solid fa-phone" style="width: 14px; color: ${accent}; font-size: 0.75rem;"></i><span>${_evtEsc(data.phone)}</span></div>` : ''}
              ${data.email ? `<div style="display: flex; align-items: center; gap: 0.5rem; color: #d4d4d8;"><i class="fa-solid fa-envelope" style="width: 14px; color: ${accent}; font-size: 0.75rem;"></i><span>${_evtEsc(data.email)}</span></div>` : ''}
              ${data.address ? `<div style="display: flex; align-items: center; gap: 0.5rem; color: #a1a1aa;"><i class="fa-solid fa-location-dot" style="width: 14px; color: #71717a; font-size: 0.75rem;"></i><span>${_evtEsc(data.address)}</span></div>` : ''}
            </div>
            ${linksHtml}
          </div>
        </div>
      </div>
    `;
  }
}

async function handleSaveNfcCard(e) {
  e.preventDefault();
  const btn = document.getElementById('btnSaveNfcCard');
  if (btn) btn.disabled = true;

  const card_title = document.getElementById('inpCardTitle').value.trim();
  const name = document.getElementById('inpName').value.trim();
  const english_name = document.getElementById('inpEnglishName').value.trim() || null;
  const company = document.getElementById('inpCompany').value.trim() || 'RansomGuard';
  const department = document.getElementById('inpDepartment').value.trim() || null;
  const position = document.getElementById('inpPosition').value.trim() || null;
  const phone = document.getElementById('inpPhone').value.trim() || null;
  const email = document.getElementById('inpEmail').value.trim() || null;
  const address = document.getElementById('inpAddress').value.trim() || null;
  const photo_url = document.getElementById('inpPhotoUrl').value.trim() || null;
  const bio = document.getElementById('inpBio').value.trim() || null;
  const theme_color = document.getElementById('inpThemeColor').value || '#38bdf8';
  const custom_links = collectLinksFromForm();

  const payload = {
    card_title, name, english_name, company, department, position,
    phone, email, address, photo_url, bio, theme_color, custom_links
  };

  try {
    let res;
    if (_selectedNfcCard && _selectedNfcCard.id) {
      // Update
      res = await fetch(`${API_BASE}/nfc/cards/${_selectedNfcCard.id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
    } else {
      // Create new
      res = await fetch(`${API_BASE}/nfc/cards`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
    }

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      throw new Error(errData.detail || '저장에 실패했습니다.');
    }

    const saved = await res.json();
    alert('NFC 디지털 명함이 성공적으로 저장되었습니다!');
    await loadNfcCards(saved.id);
  } catch (err) {
    console.error('Failed to save NFC card:', err);
    alert(`오류: ${err.message}`);
  } finally {
    if (btn) btn.disabled = false;
  }
}
window.handleSaveNfcCard = handleSaveNfcCard;

async function deleteCurrentNfcCard() {
  if (!_selectedNfcCard || !_selectedNfcCard.id) return;
  if (!confirm(`'${_selectedNfcCard.name}'의 NFC 디지털 명함을 정말 삭제하시겠습니까?`)) return;

  try {
    const res = await fetch(`${API_BASE}/nfc/cards/${_selectedNfcCard.id}`, {
      method: 'DELETE'
    });
    if (!res.ok) throw new Error('삭제 실패');
    alert('NFC 디지털 명함이 삭제되었습니다.');
    _selectedNfcCard = null;
    await loadNfcCards();
  } catch (err) {
    console.error('Failed to delete NFC card:', err);
    alert('삭제 처리 중 오류가 발생했습니다.');
  }
}
window.deleteCurrentNfcCard = deleteCurrentNfcCard;

function copyNfcUrl() {
  const url = document.getElementById('nfcTagUrlDisplay')?.textContent;
  if (!url || url.includes('저장 후') || url === '-') {
    alert('복사할 유효한 NFC 태깅 URL이 없습니다. 먼저 명함을 저장해 주세요.');
    return;
  }
  copyText(url);
  alert('NFC 태깅 URL이 클립보드에 복사되었습니다.\nNFC 라이팅 도구(NFC Tools 앱 등)에 이 URL을 기록하세요:\n' + url);
}
window.copyNfcUrl = copyNfcUrl;

async function loadNfcTagEvents() {
  const tbody = document.getElementById('nfcEventLogTableBody');
  if (!tbody) return;

  try {
    const qs = new URLSearchParams({
      event_type: 'nfc_tag',
      include_simulation: 'true',
      limit: '50'
    });
    if (_selectedNfcCard && _selectedNfcCard.device_token) {
      qs.set('token', _selectedNfcCard.device_token);
    }
    const res = await fetch(`${API_BASE}/stats/events?${qs.toString()}`);
    if (!res.ok) throw new Error('Failed to fetch events');
    const events = await res.json();

    if (!events.length) {
      tbody.innerHTML = `
        <tr>
          <td colspan="6" style="text-align: center; padding: 2rem; color: var(--text-sub);">
            <div>수집된 NFC 태깅 이벤트가 아직 없습니다.</div>
          </td>
        </tr>
      `;
      return;
    }

    tbody.innerHTML = events.map(renderNfcEventRow).join('');
  } catch (err) {
    console.error('Failed to load NFC tag events:', err);
    tbody.innerHTML = `
      <tr>
        <td colspan="6" style="text-align: center; padding: 1.5rem; color: var(--danger);">
          이벤트 로그를 불러오지 못했습니다.
        </td>
      </tr>
    `;
  }
}
window.loadNfcTagEvents = loadNfcTagEvents;

function renderNfcEventRow(evt) {
  const dt = new Date(evt.timestamp).toLocaleString();
  const eqName = (evt.payload_details && evt.payload_details.equipment_name) || (evt.equipment && evt.equipment.equipment_name) || 'NFC 명함 장비';
  const token = evt.token || '-';
  const ip = evt.ip_address || '-';
  const ua = evt.user_agent || '-';

  return `
    <tr style="border-bottom: 1px solid var(--border-color); color: #fff;">
      <td style="padding: 0.75rem 0.5rem; font-family: monospace; font-size: 0.8rem; color: var(--text-sub);">${_evtEsc(dt)}</td>
      <td style="padding: 0.75rem 0.5rem; font-weight: 500;">
        <span style="display: inline-flex; align-items: center; gap: 0.35rem;">
          <i class="fa-solid fa-rss" style="color: #38bdf8; font-size: 0.8rem;"></i>
          ${_evtEsc(eqName)}
        </span>
      </td>
      <td style="padding: 0.75rem 0.5rem; font-family: monospace; font-size: 0.78rem; color: var(--secondary);">${_evtEsc(token)}</td>
      <td style="padding: 0.75rem 0.5rem; font-family: monospace; font-size: 0.8rem;">${_evtEsc(ip)}</td>
      <td style="padding: 0.75rem 0.5rem; font-size: 0.78rem; color: var(--text-sub); max-width: 250px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap;" title="${_evtEsc(ua)}">${_evtEsc(ua)}</td>
      <td style="padding: 0.75rem 0.5rem;">
        <span class="badge" style="background: rgba(16, 185, 129, 0.2); color: #34d399; border: 1px solid #10b981; font-size: 0.72rem;">태깅 감지됨</span>
      </td>
    </tr>
  `;
}
