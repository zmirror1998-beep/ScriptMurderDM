/**
 * 剧本杀智能体 - 前端交互逻辑
 * 响应式设计，支持电脑和手机
 */

// ==================== 全局状态 ====================
const state = {
    currentView: 'list', // 'list' | 'qa' | 'fileBrowser'
    scripts: [],
    selectedScript: null,
    messages: [],
    isLoading: false
};

// ==================== DOM元素 ====================
const $ = (sel) => document.querySelector(sel);
const $$ = (sel) => document.querySelectorAll(sel);

// ==================== 初始化 ====================
document.addEventListener('DOMContentLoaded', () => {
    loadScripts();
    setupEventListeners();
    checkProcessingStatus();
});

// ==================== 检查处理状态 ====================
async function checkProcessingStatus() {
    const health = await apiRequest('/api/health');
    if (health && health.processing_scripts) {
        for (const [scriptName, status] of Object.entries(health.processing_scripts)) {
            if (status.status === 'processing') {
                showProcessProgress(scriptName);
                break;
            }
        }
    }
}

// ==================== 事件绑定 ====================
function setupEventListeners() {
    // 回车发送消息
    $('#messageInput')?.addEventListener('keypress', (e) => {
        if (e.key === 'Enter' && !e.shiftKey) {
            e.preventDefault();
            sendMessage();
        }
    });
    
    // 发送按钮
    $('#sendBtn')?.addEventListener('click', sendMessage);
    
    // 剧本卡片点击（使用事件委托）
    $('#scriptList')?.addEventListener('click', (e) => {
        const card = e.target.closest('.script-card');
        if (card) {
            const name = card.dataset.name;
            console.log('点击剧本卡片:', name);
            selectScript(name);
        }
    });
}

// ==================== API请求 ====================
async function apiRequest(url, options = {}) {
    try {
        const response = await fetch(url, options);
        
        if (!response.ok) {
            throw new Error(`HTTP ${response.status}`);
        }
        
        return await response.json();
    } catch (error) {
        console.error('API请求失败:', error);
        showToast('网络请求失败，请刷新重试');
        return null;
    }
}

// ==================== 加载剧本列表 ====================
async function loadScripts() {
    const data = await apiRequest('/api/scripts');
    if (data) {
        state.scripts = data;
        renderScriptList();
    }
}

// ==================== 渲染剧本列表 ====================
function renderScriptList() {
    const container = $('#scriptList');
    if (!container) return;

    if (state.scripts.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <div class="empty-state-icon">📁</div>
                <h3>暂无剧本</h3>
                <p>请将剧本文件夹放入「剧本列表」目录</p>
            </div>
        `;
        return;
    }

    container.innerHTML = state.scripts.map((script, index) => {
        const scriptName = script.name || '';
        return `
        <div class="script-card" data-name="${escapeHtml(scriptName)}">
            <div class="script-card-header">
                <span class="script-name">${index + 1}. ${escapeHtml(scriptName)}</span>
                <span class="script-status ${script.status === '已处理' ? 'ready' : 'pending'}">
                    ${script.status} ${script.files > 0 ? '(' + script.files + '文件)' : ''}
                </span>
            </div>
            <div class="script-info">
                ${script.status === '已处理' ? '✓ 可进行智能问答' : '⚠ 需要OCR识别处理'}
            </div>
            <div class="script-card-actions">
                <button class="script-card-btn" onclick="event.stopPropagation(); openFileModal('${escapeHtml(scriptName)}')">
                    📁 查看文件
                </button>
                <button class="script-card-btn primary" onclick="event.stopPropagation(); startQA('${escapeHtml(scriptName)}')">
                    🎭 开始问答
                </button>
            </div>
        </div>
        `;
    }).join('');
}

// ==================== 选择剧本 ====================
function selectScript(name) {
    console.log('selectScript 被调用, name:', name);
    if (!name) {
        console.error('剧本名称为空!');
        showToast('剧本名称无效');
        return;
    }
    state.selectedScript = name;
    
    // 直接开始问答
    startQA(name);
}

// ==================== 开始问答 ====================
async function startQA(scriptName) {
    // 调试信息
    console.log('开始加载剧本:', scriptName);
    
    // 切换视图
    switchView('qa');
    
    // 更新标题
    const title = $('#qaTitle');
    if (title) {
        title.textContent = scriptName;
    }
    
    // 清空消息
    state.messages = [];
    renderMessages();
    
    // 添加欢迎消息
    addMessage('ai', '正在加载剧本内容...');
    
    // 先设置状态，确保用户即使加载失败也能看到错误
    state.selectedScript = scriptName;
    
    // 构建请求数据
    const requestData = { script: scriptName };
    console.log('发送请求数据:', JSON.stringify(requestData));
    
    // 加载剧本
    const result = await apiRequest('/api/load', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json'
        },
        body: JSON.stringify(requestData)
    });
    
    console.log('收到响应:', result);

    if (result && result.success) {
        addMessage('ai', `剧本「${scriptName}」已加载完成！\n\n可以开始提问了，例如：\n• 角色有哪些？\n• 剧情是什么？\n• 线索有哪些？`, true);
    } else {
        addMessage('ai', `加载失败: ${result?.error || '未知错误'}\n\n请检查剧本是否已正确处理。`, true);
    }
}

// ==================== 发送消息 ====================
async function sendMessage() {
    const input = $('#messageInput');
    if (!input) return;
    
    const content = input.value.trim();
    if (!content || state.isLoading) return;
    
    if (!state.selectedScript) {
        showToast('请先选择一个剧本');
        return;
    }
    
    // 清空输入框
    input.value = '';
    
    // 添加用户消息
    addMessage('user', content);
    
    // 显示加载状态
    state.isLoading = true;
    updateSendButton();
    
    // 添加AI加载消息
    const loadingId = addMessage('ai', '思考中...', false, true);
    
    try {
        const result = await apiRequest('/api/ask', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                script: state.selectedScript,
                question: content,
                history: state.messages.filter(m => m.role !== 'system').map(m => ({
                    role: m.role === 'ai' ? 'assistant' : 'user',
                    content: m.content
                }))
            })
        });
        
        // 移除加载消息
        removeMessage(loadingId);
        
        if (result && result.answer) {
            addMessage('ai', result.answer, true);
        } else {
            addMessage('ai', '抱歉，发生了错误，请重试。', true);
        }
    } catch (error) {
        removeMessage(loadingId);
        addMessage('ai', '网络错误，请检查连接后重试。', true);
    }
    
    state.isLoading = false;
    updateSendButton();
}

// ==================== 消息管理 ====================
function addMessage(role, content, showTime = false, isLoading = false) {
    const id = Date.now() + Math.random();
    
    state.messages.push({
        id,
        role,
        content,
        time: new Date().toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' }),
        isLoading
    });
    
    renderMessages();
    scrollToBottom();
    
    return id;
}

function removeMessage(id) {
    state.messages = state.messages.filter(m => m.id !== id);
    renderMessages();
}

function renderMessages() {
    const container = $('#chatContainer');
    if (!container) return;
    
    if (state.messages.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <div class="empty-state-icon">💬</div>
                <h3>开始对话</h3>
                <p>输入问题，我会根据剧本内容回答</p>
            </div>
        `;
        return;
    }
    
    container.innerHTML = state.messages.map(msg => `
        <div class="message ${msg.role} ${msg.isLoading ? 'loading' : ''}" data-id="${msg.id}">
            <div class="message-content">${escapeHtml(msg.content)}</div>
            ${msg.showTime && !msg.isLoading ? `<div class="message-time">${msg.time}</div>` : ''}
        </div>
    `).join('');
}

// ==================== 视图切换 ====================
function switchView(view) {
    state.currentView = view;
    
    const listView = $('#listView');
    const qaView = $('#qaView');
    const fileBrowserView = $('#fileBrowserView');
    
    listView?.classList.add('hidden');
    qaView?.classList.add('hidden');
    fileBrowserView?.classList.add('hidden');
    
    if (view === 'list') {
        listView?.classList.remove('hidden');
    } else if (view === 'qa') {
        qaView?.classList.remove('hidden');
    } else if (view === 'fileBrowser') {
        fileBrowserView?.classList.remove('hidden');
    }
}

function backToList() {
    state.selectedScript = null;
    switchView('list');
    loadScripts(); // 刷新列表
}

// ==================== 工具函数 ====================
function escapeHtml(text) {
    if (!text) return '';
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function scrollToBottom() {
    const container = $('#chatContainer');
    if (container) {
        setTimeout(() => {
            container.scrollTop = container.scrollHeight;
        }, 50);
    }
}

function updateSendButton() {
    const btn = $('#sendBtn');
    if (btn) {
        btn.disabled = state.isLoading;
        btn.innerHTML = state.isLoading ? '<div class="loading-spinner" style="width:20px;height:20px;"></div>' : '➤';
    }
}

function showToast(message) {
    // 移除现有toast
    const existing = $('.toast');
    if (existing) existing.remove();
    
    const toast = document.createElement('div');
    toast.className = 'toast';
    toast.textContent = message;
    document.body.appendChild(toast);
    
    setTimeout(() => toast.remove(), 3000);
}

function showConfirmModal(message, onConfirm) {
    const modal = document.createElement('div');
    modal.className = 'modal-overlay';
    modal.innerHTML = `
        <div class="modal-content">
            <h3>确认操作</h3>
            <p style="color:#ccc;margin-top:10px;">${message}</p>
            <div class="modal-buttons">
                <button class="modal-btn cancel" onclick="this.closest('.modal-overlay').remove()">取消</button>
                <button class="modal-btn confirm" onclick="this.closest('.modal-overlay').remove(); (${onConfirm.toString()})()">确定</button>
            </div>
        </div>
    `;
    document.body.appendChild(modal);
    
    // 点击遮罩关闭
    modal.addEventListener('click', (e) => {
        if (e.target === modal) modal.remove();
    });
}

// ==================== 工具提示 ====================
function showQuickHelp() {
    showToast('提示：可直接输入剧本相关问题，我会从剧本内容中查找答案');
}

// ==================== 文件上传处理 ====================
let processPollingInterval = null;

async function handleFileUpload(input) {
    const file = input.files[0];
    if (!file) return;
    
    // 显示上传进度
    const progressEl = $('#uploadProgress');
    const statusText = $('#uploadStatusText');
    if (progressEl) {
        progressEl.classList.remove('hidden');
        if (statusText) statusText.textContent = '正在上传并解压...';
    }
    
    try {
        const formData = new FormData();
        formData.append('file', file);
        
        const response = await fetch('/api/upload', {
            method: 'POST',
            body: formData
        });
        
        const result = await response.json();
        
        if (result.success) {
            showToast(`解压成功：${result.folder}`);
            
            // 如果正在自动处理，显示处理进度
            if (result.auto_processing) {
                showProcessProgress(result.folder);
            }
            
            // 刷新剧本列表
            loadScripts();
        } else {
            showToast(`上传失败：${result.error}`);
        }
    } catch (error) {
        console.error('上传出错:', error);
        showToast('上传失败，请重试');
    } finally {
        // 隐藏上传进度
        if (progressEl) {
            progressEl.classList.add('hidden');
        }
        // 清空文件输入，允许重复选择同一文件
        input.value = '';
    }
}

// ==================== OCR处理进度 ====================
let processLog = [];

function showProcessProgress(scriptName) {
    const progressEl = $('#processProgress');
    const scriptNameEl = $('#processScriptName');
    const statusTextEl = $('#processStatusText');
    const logEl = $('#processLog');

    if (progressEl) {
        progressEl.classList.remove('hidden');
        if (scriptNameEl) scriptNameEl.textContent = scriptName;
        if (statusTextEl) statusTextEl.textContent = '开始处理...';
    }

    // 清空日志
    processLog = [];
    if (logEl) logEl.innerHTML = '';

    // 开始轮询处理状态
    if (processPollingInterval) {
        clearInterval(processPollingInterval);
    }

    processPollingInterval = setInterval(() => {
        pollProcessStatus(scriptName);
    }, 2000);
}

function addProcessLog(message, type = 'info') {
    const logEl = $('#processLog');
    if (!logEl) return;

    processLog.push({ message, type, time: new Date().toLocaleTimeString() });

    // 保持日志在最新位置
    const logItem = document.createElement('div');
    logItem.className = `process-log-item ${type}`;
    logItem.textContent = `[${logItem.time || new Date().toLocaleTimeString()}] ${message}`;
    logEl.appendChild(logItem);
    logEl.scrollTop = logEl.scrollHeight;

    // 更新状态文本
    const statusTextEl = $('#processStatusText');
    if (statusTextEl) {
        statusTextEl.textContent = message;
    }
}

async function pollProcessStatus(scriptName) {
    try {
        const response = await fetch(`/api/process_status/${encodeURIComponent(scriptName)}`);
        const result = await response.json();

        // 更新进度条
        if (result.progress !== undefined && result.progress >= 0) {
            updateProcessProgress({
                progress: result.progress,
                fileName: result.fileName || '',
                page: result.page || 0,
                totalPages: result.totalPages || 0,
                current: result.current || 0,
                total: result.total || 0
            });
        }

        // 添加到日志
        if (result.message) {
            addProcessLog(result.message, result.status === 'error' ? 'error' : 'info');
        }

        // 处理完成
        if (result.status === 'done' || result.status === 'pending') {
            clearInterval(processPollingInterval);
            processPollingInterval = null;

            setTimeout(() => {
                const progressEl = $('#processProgress');
                if (progressEl) {
                    progressEl.classList.add('hidden');
                }
                loadScripts();
                showToast('文档识别完成！可以开始使用了。');
            }, 3000);
        }

        // 处理出错
        if (result.status === 'error') {
            clearInterval(processPollingInterval);
            processPollingInterval = null;
            showToast(`处理出错: ${result.message}`);
        }
    } catch (error) {
        console.error('轮询处理状态失败:', error);
    }
}

function refreshScriptList() {
    loadScripts();
}

// ==================== 文件预览功能 ====================
let currentScriptName = '';
let fileTreeData = [];      // 树形结构数据
let currentFilter = 'all';  // 当前筛选类型

function openFileModal(scriptName) {
    currentScriptName = scriptName;
    
    // 切换到文件浏览视图
    switchView('fileBrowser');
    
    const container = $('#fileListContainer');
    const title = $('#fileBrowserTitle');
    
    if (title) title.textContent = scriptName;
    if (container) container.innerHTML = '<div class="loading-spinner" style="margin: 40px auto;"></div>';

    fetch(`/api/script_files/${encodeURIComponent(scriptName)}`)
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                fileTreeData = data.files || [];
                renderFileExplorer(fileTreeData);
            } else {
                container.innerHTML = `<p style="color:#e94560;text-align:center;padding:40px;">加载失败: ${data.error}</p>`;
            }
        })
        .catch(err => {
            container.innerHTML = `<p style="color:#e94560;text-align:center;padding:40px;">加载失败: ${err}</p>`;
        });
}

function backFromFileBrowser() {
    switchView('list');
    loadScripts(); // 刷新列表
}

// 统计文件总数
function countFiles(items) {
    let count = 0;
    items.forEach(item => {
        if (item.type === 'folder' && item.children) {
            count += countFiles(item.children);
        } else if (item.type === 'file') {
            count++;
        }
    });
    return count;
}

// 文件类型图标映射
const fileTypeConfig = {
    pdf:   { icon: '📄', color: '#e94560', label: 'PDF' },
    image: { icon: '🖼️', color: '#4ecdc4', label: '图片' },
    audio: { icon: '🎵', color: '#a66cff', label: '音频' },
    video: { icon: '🎬', color: '#ffd93d', label: '视频' },
    text:  { icon: '📝', color: '#74b9ff', label: '文本' },
    word:  { icon: '📃', color: '#45b7d1', label: 'Word' },
    excel: { icon: '📊', color: '#6c5ce7', label: 'Excel' },
    ppt:   { icon: '📽️', color: '#ff7675', label: 'PPT' }
};

// 现代化文件浏览器渲染
function renderFileExplorer(items, container) {
    if (!container) container = $('#fileListContainer');
    if (!container) return;

    if (!items || items.length === 0) {
        container.innerHTML = `
            <div class="explorer-empty">
                <div class="explorer-empty-icon">📂</div>
                <div class="explorer-empty-text">暂无文件</div>
            </div>
        `;
        return;
    }

    let html = '<div class="file-explorer">';
    
    items.forEach(item => {
        if (item.type === 'folder') {
            html += renderFolder(item);
        } else if (item.type === 'file') {
            html += renderFileItem(item);
        }
    });
    
    html += '</div>';
    container.innerHTML = html;
}

// 渲染文件夹
function renderFolder(folder) {
    const childCount = countFiles(folder.children || []);
    const folderIcon = getFolderIcon(folder.name);
    
    return `
        <div class="explorer-folder" data-folder="${escapeHtml(folder.name)}">
            <div class="folder-row" onclick="toggleFolder(this)">
                <span class="folder-toggle">▶</span>
                <span class="folder-icon">${folderIcon}</span>
                <span class="folder-name">${escapeHtml(folder.name)}</span>
                <span class="folder-count">${childCount} 个文件</span>
            </div>
            <div class="folder-children" style="display: none;">
                ${(folder.children || []).map(item => 
                    item.type === 'folder' ? renderFolder(item) : renderFileItem(item)
                ).join('')}
            </div>
        </div>
    `;
}

// 渲染文件
function renderFileItem(file) {
    const config = fileTypeConfig[file.fileType] || { icon: '📄', color: '#888', label: '文件' };
    
    return `
        <div class="explorer-file" onclick="showFileInfo('${escapeHtml(file.path).replace(/'/g, "\\'")}', '${escapeHtml(file.name).replace(/'/g, "\\'")}', '${file.fileType}')">
            <span class="file-icon" style="color: ${config.color}">${config.icon}</span>
            <div class="file-info">
                <span class="file-name">${escapeHtml(file.name)}</span>
                <span class="file-meta">${config.label} · ${file.ext || ''}</span>
            </div>
            <span class="file-arrow">›</span>
        </div>
    `;
}

// 获取文件夹图标
function getFolderIcon(folderName) {
    const name = folderName.toLowerCase();
    if (name.includes('卡牌') || name.includes('card')) return '🎴';
    if (name.includes('角色') || name.includes('人物')) return '👤';
    if (name.includes('线索') || name.includes('证据')) return '🔍';
    if (name.includes('剧本') || name.includes('脚本')) return '📜';
    if (name.includes('图片') || name.includes('图像')) return '🖼️';
    if (name.includes('音频') || name.includes('音乐')) return '🎵';
    if (name.includes('视频')) return '🎬';
    if (name.includes('结果') || name.includes('分析')) return '📊';
    return '📁';
}

// 展开/折叠文件夹
function toggleFolder(row) {
    const folderDiv = row.closest('.explorer-folder');
    const children = folderDiv.querySelector('.folder-children');
    const toggle = row.querySelector('.folder-toggle');
    
    if (children.style.display === 'none') {
        children.style.display = 'block';
        toggle.textContent = '▼';
        folderDiv.classList.add('expanded');
    } else {
        children.style.display = 'none';
        toggle.textContent = '▶';
        folderDiv.classList.remove('expanded');
    }
}

// 显示文件信息（不解析内容，只展示文件信息）
function showFileInfo(path, name, fileType) {
    const modal = $('#previewModal');
    const title = $('#previewTitle');
    const badge = $('#previewTypeBadge');
    const body = $('#previewBody');

    if (!modal || !body) {
        console.error('预览模态框元素未找到');
        return;
    }

    // 显示预览模态框
    modal.classList.remove('hidden');
    if (title) title.textContent = name;

    const config = fileTypeConfig[fileType] || { icon: '📄', color: '#888', label: '文件' };
    if (badge) badge.textContent = config.label;
    if (badge) badge.style.background = config.color;

    // 先显示加载状态
    body.innerHTML = '<div class="loading-spinner"></div>';

    const fileUrl = `/api/file/${encodeURIComponent(currentScriptName)}/${encodeURIComponent(path)}`;
    console.log('[DEBUG] 请求文件:', fileUrl);

    let content = '';
    switch (fileType) {
        case 'image':
            content = `
                <div class="preview-image-container">
                    <img src="${fileUrl}" alt="${escapeHtml(name)}" onclick="toggleFullscreen(this)" class="preview-image" onerror="this.parentElement.innerHTML='<p style=\\'color:#e94560;\\'>图片加载失败</p>'">
                </div>
            `;
            break;
        case 'audio':
            content = `
                <div class="preview-media-container">
                    <div class="media-icon">🎵</div>
                    <audio controls class="preview-audio"><source src="${fileUrl}" type="audio/mpeg" onerror="this.parentElement.innerHTML='<p style=\\'color:#e94560;\\'>音频加载失败</p>'"></audio>
                </div>
            `;
            break;
        case 'video':
            content = `
                <div class="preview-media-container">
                    <video controls class="preview-video"><source src="${fileUrl}" type="video/mp4" onerror="this.parentElement.innerHTML='<p style=\\'color:#e94560;\\'>视频加载失败</p>'"></video>
                </div>
            `;
            break;
        case 'pdf':
            content = `
                <div class="preview-pdf-container">
                    <iframe src="${fileUrl}#toolbar=0&navpanes=0&scrollbar=1" onerror="this.parentElement.innerHTML='<p style=\\'color:#e94560;\\'>PDF加载失败</p>'"></iframe>
                </div>
            `;
            break;
        default:
            // 文本文件显示内容
            fetch(fileUrl)
                .then(res => {
                    if (!res.ok) throw new Error('文件加载失败');
                    return res.text();
                })
                .then(text => {
                    body.innerHTML = `<div class="preview-text">${escapeHtml(text)}</div>`;
                })
                .catch(() => {
                    body.innerHTML = '<p style="color:#e94560;">文件加载失败，请检查文件是否存在</p>';
                });
            return;
    }
    body.innerHTML = content;
}

function filterFiles(type) {
    currentFilter = type;
    document.querySelectorAll('.filter-tab').forEach(tab => {
        tab.classList.toggle('active', tab.dataset.type === type);
    });

    if (type === 'all') {
        renderFileExplorer(fileTreeData);
    } else {
        const filtered = flattenAndFilter(fileTreeData, type);
        renderFilteredView(filtered);
    }
}

function flattenAndFilter(items, type) {
    let result = [];
    items.forEach(item => {
        if (item.type === 'folder' && item.children) {
            result = result.concat(flattenAndFilter(item.children, type));
        } else if (item.type === 'file' && item.fileType === type) {
            result.push(item);
        }
    });
    return result;
}

function renderFilteredView(files) {
    const container = $('#fileListContainer');
    if (!container) return;

    if (files.length === 0) {
        container.innerHTML = `
            <div class="explorer-empty">
                <div class="explorer-empty-icon">🔍</div>
                <div class="explorer-empty-text">没有找到匹配的文件</div>
            </div>
        `;
        return;
    }

    let html = '<div class="file-explorer filtered">';
    files.forEach(file => {
        html += renderFileItem(file);
    });
    html += '</div>';
    container.innerHTML = html;
}

function previewFile(path, name, fileType) {
    const modal = $('#previewModal');
    const title = $('#previewTitle');
    const badge = $('#previewTypeBadge');
    const body = $('#previewBody');

    if (!modal || !body) return;

    modal.classList.remove('hidden');
    if (title) title.textContent = name;
    if (badge) badge.textContent = fileType.toUpperCase();

    const fileUrl = `/api/file/${encodeURIComponent(currentScriptName)}/${encodeURIComponent(path)}`;

    let content = '';
    switch (fileType) {
        case 'image':
            content = `<img src="${fileUrl}" alt="${escapeHtml(name)}" onclick="toggleFullscreen(this)">`;
            break;
        case 'audio':
            content = `<audio controls autoplay><source src="${fileUrl}" type="audio/mpeg">您的浏览器不支持音频播放</audio>`;
            break;
        case 'video':
            content = `<video controls autoplay><source src="${fileUrl}" type="video/mp4">您的浏览器不支持视频播放</video>`;
            break;
        case 'pdf':
            content = `<div class="preview-pdf-container"><iframe src="${fileUrl}#toolbar=0&navpanes=0&scrollbar=1" loading="lazy"></iframe></div>`;
            break;
        case 'text':
            body.innerHTML = '<div class="loading-spinner"></div>';
            fetch(fileUrl)
                .then(res => res.text())
                .then(text => {
                    body.innerHTML = `<div class="preview-text">${escapeHtml(text)}</div>`;
                })
                .catch(() => {
                    body.innerHTML = '<p style="color:#e94560;">加载失败</p>';
                });
            return;
        default:
            content = `<p style="color:#888;">暂不支持预览此类型文件</p>`;
    }
    body.innerHTML = content;
}

function closePreviewModal(event) {
    // 阻止点击模态框内容时关闭
    if (event && event.target !== event.currentTarget) return;

    const modal = $('#previewModal');
    if (modal) {
        modal.classList.add('hidden');
    }

    // 清空预览内容
    const body = $('#previewBody');
    if (body) body.innerHTML = '';

    console.log('[DEBUG] 预览已关闭，文件列表仍在');
    // 注意：不需要关闭 fileModal，它应该在后台保持打开状态
}

function toggleFullscreen(img) {
    if (document.fullscreenElement) {
        document.exitFullscreen();
    } else {
        img.requestFullscreen();
    }
}

// ==================== 改进的进度显示 ====================
let currentProcessData = { total: 0, current: 0, fileName: '', page: 0, totalPages: 0 };

function updateProcessProgress(data) {
    currentProcessData = { ...currentProcessData, ...data };

    const bar = $('#processBar');
    const fileName = $('#processFileName');
    const pageInfo = $('#processPageInfo');

    if (bar) {
        const percent = currentProcessData.total > 0
            ? Math.round((currentProcessData.current / currentProcessData.total) * 100)
            : 0;
        bar.style.width = `${percent}%`;
    }

    if (fileName) {
        fileName.textContent = currentProcessData.fileName || '处理中...';
    }

    if (pageInfo) {
        if (currentProcessData.totalPages > 0) {
            pageInfo.textContent = `第 ${currentProcessData.page}/${currentProcessData.totalPages} 页`;
        } else if (currentProcessData.current > 0) {
            pageInfo.textContent = `已处理 ${currentProcessData.current}/${currentProcessData.total} 个文件`;
        }
    }
}
