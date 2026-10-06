/* RansomGuard SAT Center Dashboard JS */
const API_BASE = '/api/v1';
const LS_KEY_INCLUDE_SIMULATION = 'rg_include_simulation';
let threatChart = null;
let currentTargetUserIdForDevice = null;

/* LocalStorage Simulation Toggle Helpers */
function getIncludeSimulationState() {
  return localStorage.getItem(LS_KEY_INCLUDE_SIMULATION) === 'true';
}

function handleSimulationToggleChange(checked) {
  localStorage.setItem(LS_KEY_INCLUDE_SIMULATION, checked ? 'true' : 'false');
  loadOverviewStats();
  loadRecentEvents(false);
}

function initSimulationToggle() {
  const toggleEl = document.getElementById('includeSimulationToggle');
  if (toggleEl) {
    toggleEl.checked = getIncludeSimulationState();
    toggleEl.addEventListener('change', function(e) {
      handleSimulationToggleChange(e.target.checked);
    });
  }
}

// 전역 window 바인딩
window.getIncludeSimulationState = getIncludeSimulationState;
window.initSimulationToggle = initSimulationToggle;
window.handleSimulationToggleChange = handleSimulationToggleChange;
window.toggleIncludeSimulation = handleSimulationToggleChange;

document.addEventListener('DOMContentLoaded', () => {
  initNavigation();
  initSimulationToggle();
  loadOverviewStats();
  loadUsersAndDevices();
  loadRecentEvents(false);
  loadRecentEvents(true);

  // 최초 로드 시 URL Hash 검사하여 탭 전환
  handleInitialHash();

  // 자동 새로고침 (5초마다 대시보드 통계 및 이벤트 피드 동기화)
  setInterval(() => {
    loadOverviewStats();
    loadRecentEvents(false);
    loadRecentEvents(true);
  }, 5000);
});

/* Navigation Tab Switcher with URL Hash Support */
function initNavigation() {
  const navItems = document.querySelectorAll('.nav-item');
  navItems.forEach(item => {
    item.addEventListener('click', () => {
      const targetTab = item.getAttribute('data-tab');
      const hashName = targetTab.replace('-tab', '');
      window.location.hash = hashName; // URL 주소창 Hash 변경 (예: #users)
    });
  });

  // URL Hash 변경 수신기 (새로고침, 뒤로가기, 해시 변경 감지)
  window.addEventListener('hashchange', () => {
    switchTabFromHash();
  });
}

function handleInitialHash() {
  if (window.location.hash) {
    switchTabFromHash();
  } else {
    // 디폴트 overview
    switchTab('overview-tab');
  }
}

function switchTabFromHash() {
  const hash = window.location.hash.replace('#', '');
  if (!hash) return;
  const targetTabId = `${hash}-tab`;
  if (document.getElementById(targetTabId)) {
    switchTab(targetTabId);
  }
}

function switchTab(targetTabId) {
  const navItems = document.querySelectorAll('.nav-item');
  navItems.forEach(i => {
    if (i.getAttribute('data-tab') === targetTabId) {
      i.classList.add('active');
    } else {
      i.classList.remove('active');
    }
  });

  document.querySelectorAll('.tab-content').forEach(tab => {
    tab.classList.remove('active');
  });

  const activeTabEl = document.getElementById(targetTabId);
  if (activeTabEl) {
    activeTabEl.classList.add('active');
  }

  // 탭별 데이터 로드
  if (targetTabId === 'users-tab') {
    loadUsersAndDevices();
  } else if (targetTabId === 'equipments-tab') {
    loadTrainingEquipments();
  } else if (targetTabId === 'overview-tab') {
    loadOverviewStats();
    loadRecentEvents(false);
  } else if (targetTabId === 'simulator-tab') {
    loadRecentEvents(true);
  } else if (targetTabId === 'campaigns-tab') {
    loadUsersAndDevices();
    updateEmailTemplatePreview();
  }
}

/* 1. Overview KPI Stats & Chart */
async function loadOverviewStats() {
  try {
    const includeSim = getIncludeSimulationState();
    const res = await fetch(`${API_BASE}/stats/overview?include_simulation=${includeSim}`);
    if (!res.ok) return;
    const data = await res.json();

    document.getElementById('kpi-total-users').innerText = data.total_users;
    document.getElementById('kpi-total-devices').innerText = data.total_devices || 0;
    document.getElementById('kpi-total-equipments').innerText = data.total_equipments || 0;
    document.getElementById('kpi-total-events').innerText = data.total_events;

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
    'email_open': { name: '피싱 이메일 개봉', icon: 'fa-envelope-open-text', badgeClass: 'badge-email_open', color: '#22d3ee' },
    'link_click': { name: '피싱 링크 클릭', icon: 'fa-arrow-pointer', badgeClass: 'badge-link_click', color: '#fbbf24' },
    'form_submit': { name: '비밀번호 폼 제출', icon: 'fa-key', badgeClass: 'badge-form_submit', color: '#f87171' },
    'ducky_beacon': { name: 'USB 러버더키 비콘', icon: 'fa-usb', badgeClass: 'badge-ducky_beacon', color: '#c084fc' }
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

  const newData = [stats.email_open_count, stats.link_click_count, stats.form_submit_count, stats.ducky_beacon_count];

  if (threatChart) {
    threatChart.data.datasets[0].data = newData;
    threatChart.update();
  } else {
    threatChart = new Chart(ctx, {
      type: 'doughnut',
      data: {
        labels: ['이메일 개봉 (Pixel)', '링크 클릭 (Click)', '폼 제출 (Form)', 'USB 러버더키 (Beacon)'],
        datasets: [{
          data: newData,
          backgroundColor: ['#22d3ee', '#fbbf24', '#f87171', '#c084fc'],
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
async function loadRecentEvents(isSim = false) {
  try {
    let url = `${API_BASE}/stats/events?limit=20`;
    if (isSim) {
      url += `&is_simulation=true`;
    } else {
      const includeSim = getIncludeSimulationState();
      url += `&include_simulation=${includeSim}`;
    }
    const res = await fetch(url);
    if (!res.ok) return;
    const events = await res.json();

    const targetFeedId = isSim ? 'simEventFeedList' : 'eventFeedList';
    const feedEl = document.getElementById(targetFeedId);
    if (!feedEl) return;

    if (events.length === 0) {
      feedEl.innerHTML = `<div style="color: var(--text-sub); text-align: center; padding: 2rem;">수집된 ${isSim ? '시뮬레이션 모의' : '실제 훈련'} 위협 이벤트가 없습니다.</div>`;
      return;
    }

    feedEl.innerHTML = events.map(evt => {
      const timeStr = new Date(evt.timestamp).toLocaleTimeString();
      const details = evt.payload_details || {};
      const isUnregistered = details.user_status === 'unregistered' || (!evt.user_id && (details.raw_email || details.user_email || details.mac_or_serial));

      let userTagStr = '';
      if (details.user_name) {
        userTagStr = `[${details.user_name}]`;
      } else if (details.user_email) {
        userTagStr = `[${details.user_email}]`;
      } else if (details.mac_or_serial) {
        userTagStr = `[MAC: ${details.mac_or_serial}]`;
      }

      if (details.hostname) {
        userTagStr += ` (PC: ${details.hostname})`;
      }

      const simTag = evt.is_simulation ? `<span class="badge" style="background: rgba(148, 163, 184, 0.2); color: #cbd5e1; border: 1px solid #475569; margin-right: 4px;">TEST SIM</span>` : '';
      const unregTag = isUnregistered ? `<span class="badge" style="background: rgba(239, 68, 68, 0.2); color: #f87171; border: 1px solid #ef4444; margin-right: 4px;">미등록 시도</span>` : '';

      return `
        <div class="event-item">
          <div>
            ${simTag}
            ${unregTag}
            <span class="badge badge-${evt.event_type}">${evt.event_type}</span>
            <span style="margin-left: 0.5rem; color: var(--text-main); font-weight: 500;">${evt.ip_address}</span>
            <span style="margin-left: 0.5rem; color: var(--text-sub); font-size: 0.78rem;">${userTagStr}</span>
          </div>
          <div style="color: var(--text-sub); font-size: 0.78rem;">${timeStr}</div>
        </div>
      `;
    }).join('');
  } catch (err) {
    console.error('Failed to load events:', err);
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
    let icon = 'fa-desktop';
    if (d.device_type === 'mobile') icon = 'fa-mobile-screen-button';
    if (d.device_type === 'laptop') icon = 'fa-laptop';
    if (d.device_type === 'tablet') icon = 'fa-tablet-screen-button';

    return `
      <div class="device-chip">
        <i class="fa-solid ${icon}"></i> ${d.device_name}
        <i class="fa-solid fa-xmark" style="cursor:pointer; margin-left:4px; color: var(--danger);" onclick="deleteDevice(${d.id})"></i>
      </div>
    `;
  }).join('');

  return `
    <div class="user-card">
      <div class="user-header">
        <div class="user-avatar">${user.name.charAt(0)}</div>
        <div style="flex:1;">
          <div style="font-weight:700; color:#fff;">${user.name} <span style="font-size:0.78rem; color:var(--text-sub); font-weight:normal;">(${user.position || '직원'})</span></div>
          <div style="font-size:0.8rem; color:var(--text-muted);">${user.email}</div>
        </div>
        <button class="btn btn-secondary btn-sm" onclick="deleteUser(${user.id})" title="사용자 삭제">
          <i class="fa-solid fa-trash" style="color:var(--danger);"></i>
        </button>
      </div>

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
          <div class="user-header">
            <div class="user-avatar" style="background: linear-gradient(135deg, var(--secondary), var(--primary));">
              <i class="fa-solid ${icon}"></i>
            </div>
            <div style="flex:1;">
              <div style="font-weight:700; color:#fff;">${eq.equipment_name}</div>
              <div style="font-size:0.8rem; color:var(--text-muted);">${eq.equipment_type} | Serial: ${eq.serial_number || 'N/A'}</div>
            </div>
            <button class="btn btn-secondary btn-sm" onclick="deleteEquipment(${eq.id})" title="장비 삭제">
              <i class="fa-solid fa-trash" style="color:var(--danger);"></i>
            </button>
          </div>

          <div style="font-size:0.8rem; color:var(--text-muted); margin-bottom:0.4rem;">
            ${eq.description || '설명 없음'}
          </div>

          <div style="font-size:0.75rem; color:var(--text-sub); border-top:1px solid var(--border-color); padding-top:0.5rem; display:flex; justify-content:space-between;">
            <span><i class="fa-solid fa-user-pen"></i> ${creatorText}</span>
            <span>Token: ${eq.device_token.substring(0, 10)}...</span>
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
  document.getElementById('addUserModal').classList.add('open');
}

function closeAddUserModal() {
  document.getElementById('addUserModal').classList.remove('open');
}

async function handleAddUserSubmit(e) {
  e.preventDefault();
  const name = document.getElementById('userNameInput').value;
  const email = document.getElementById('userEmailInput').value;
  const position = document.getElementById('userPositionInput').value;
  const department_name = document.getElementById('userDeptInput').value;

  try {
    const res = await fetch(`${API_BASE}/users/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, email, position, department_name })
    });

    if (res.ok) {
      closeAddUserModal();
      document.getElementById('addUserForm').reset();
      window.location.reload();
    } else {
      alert('사용자 등록에 실패하였습니다.');
    }
  } catch (err) {
    console.error(err);
  }
}

function openAddDeviceModal(userId, userName) {
  currentTargetUserIdForDevice = userId;
  document.getElementById('targetUserNameSpan').innerText = userName;
  document.getElementById('addDeviceModal').classList.add('open');
}

function closeAddDeviceModal() {
  document.getElementById('addDeviceModal').classList.remove('open');
}

async function handleAddDeviceSubmit(e) {
  e.preventDefault();
  if (!currentTargetUserIdForDevice) return;

  const device_name = document.getElementById('deviceNameInput').value;
  const device_type = document.getElementById('deviceTypeSelect').value;
  const os_info = document.getElementById('deviceOsInput').value;

  try {
    const res = await fetch(`${API_BASE}/users/${currentTargetUserIdForDevice}/devices`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ device_name, device_type, os_info })
    });

    if (res.ok) {
      closeAddDeviceModal();
      document.getElementById('addDeviceForm').reset();
      loadUsersAndDevices();
    } else {
      alert('기기 등록에 실패하였습니다.');
    }
  } catch (err) {
    console.error(err);
  }
}

function openAddEquipmentModal() {
  document.getElementById('addEquipmentModal').classList.add('open');
}

function closeAddEquipmentModal() {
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

  try {
    const res = await fetch(`${API_BASE}/equipments/`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ equipment_name, equipment_type, serial_number, description, created_by_user_id })
    });

    if (res.ok) {
      closeAddEquipmentModal();
      document.getElementById('addEquipmentForm').reset();
      loadTrainingEquipments();
    } else {
      alert('훈련 장비 등록에 실패하였습니다.');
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
  const token = 'TE-SIM-PIXEL-001';
  await fetch(`${API_BASE}/track/pixel`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token: token, user_email: 'user1@ransomguard.com', is_simulation: true })
  });
  alert(`[시뮬레이터] 피싱 이메일 개봉 픽셀 모의 POST 요청이 전송되었습니다. (Equipment Token: ${token})`);
  loadRecentEvents(true);
}

async function simulateClick() {
  const token = 'TE-SIM-CLICK-001';
  await fetch(`${API_BASE}/track/click`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token: token, user_email: 'user2@ransomguard.com', target_url: 'https://phish.ransomguard.com/login', is_simulation: true })
  });
  alert(`[시뮬레이터] 피싱 링크 클릭 모의 POST 요청이 전송되었습니다. (Equipment Token: ${token})`);
  loadRecentEvents(true);
}

async function simulateFormSubmit() {
  const token = 'TE-SIM-FORM-001';
  const res = await fetch(`${API_BASE}/track/submit`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      token: token,
      user_email: 'user3@ransomguard.com',
      submitted_email_or_id: 'user3@ransomguard.com',
      password: 'SuperSecretPassword123!',
      is_simulation: true
    })
  });
  const data = await res.json();
  alert(`[시뮬레이터] 피싱 폼 비밀번호 입력 시도가 로깅되었습니다.\n결과: ${data.message}`);
  loadRecentEvents(true);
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
  } else {
    alert('비콘 시크릿 토큰 인증 실패');
  }
}

/* 6. Web Email Campaign Dispatching (Mailtrap SDK) & Realtime Preview */
function updateEmailTemplatePreview() {
  const templateSelect = document.getElementById('sendEmailTemplateSelect');
  const targetNameInput = document.getElementById('sendEmailTargetName');
  const iframe = document.getElementById('emailTemplatePreviewIframe');
  if (!templateSelect || !iframe) return;

  const templateId = templateSelect.value || 'phishing_sample';
  const targetName = (targetNameInput && targetNameInput.value.trim()) ? targetNameInput.value.trim() : '홍길동';

  iframe.src = `${API_BASE}/emails/template/preview?template_id=${templateId}&target_name=${encodeURIComponent(targetName)}`;
}

function handleEmailTemplateSelectChange(selectElem) {
  const selectedOpt = selectElem.options[selectElem.selectedIndex];
  if (!selectedOpt || !selectedOpt.value) return;

  const defaultSubject = selectedOpt.getAttribute('data-subject');
  if (defaultSubject) {
    document.getElementById('sendEmailSubject').value = defaultSubject;
  }

  updateEmailTemplatePreview();
}

function handleTargetUserSelectChange(selectElem) {
  const selectedOpt = selectElem.options[selectElem.selectedIndex];
  const emailInput = document.getElementById('sendEmailTargetEmail');
  const nameInput = document.getElementById('sendEmailTargetName');

  if (!selectedOpt || !selectedOpt.value) {
    if (emailInput) {
      emailInput.readOnly = false;
      emailInput.classList.remove('input-readonly');
    }
    if (nameInput) {
      nameInput.readOnly = false;
      nameInput.classList.remove('input-readonly');
    }
    updateEmailTemplatePreview();
    return;
  }

  const email = selectedOpt.getAttribute('data-email');
  const name = selectedOpt.getAttribute('data-name');
  if (emailInput && email) {
    emailInput.value = email;
    emailInput.readOnly = true;
    emailInput.classList.add('input-readonly');
  }
  if (nameInput && name) {
    nameInput.value = name;
    nameInput.readOnly = true;
    nameInput.classList.add('input-readonly');
  }

  updateEmailTemplatePreview();
}

window.updateEmailTemplatePreview = updateEmailTemplatePreview;

async function handleSendEmailSubmit(e) {
  e.preventDefault();
  const templateId = document.getElementById('sendEmailTemplateSelect').value;
  const userIdVal = document.getElementById('sendEmailUserSelect').value;
  const targetEmail = document.getElementById('sendEmailTargetEmail').value;
  const targetName = document.getElementById('sendEmailTargetName').value;
  const subject = document.getElementById('sendEmailSubject').value;
  const isSimulation = document.getElementById('sendEmailIsSimulation').checked;

  try {
    const payload = {
      user_id: userIdVal ? parseInt(userIdVal, 10) : null,
      target_email: targetEmail,
      target_name: targetName,
      template_id: templateId || 'phishing_sample',
      subject: subject,
      is_simulation: isSimulation
    };

    const res = await fetch(`${API_BASE}/emails/send`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });

    const data = await res.json();
    if (res.ok && data.sent) {
      alert(`[이메일 훈련 발송 성공]\n수신자: ${data.to}\n고유 메일 토큰: ${data.email_token}\n발송 방식: ${data.method}\n결과: ${data.message}`);
      loadRecentEvents(isSimulation);
    } else {
      alert(`[이메일 발송 실패]\n${data.message || '이메일 발송에 실패했습니다.'}`);
    }
  } catch (err) {
    console.error('Failed to dispatch phishing email:', err);
    alert('이메일 발송 중 네트워크 오류가 발생했습니다.');
  }
}


