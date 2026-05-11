/**
 * 剧本杀智能体 - 前端交互逻辑
 * 响应式设计，支持电脑和手机
 */

// ==================== 全局状态 ====================
const state = {
    currentView: 'list', // 'list' | 'qa'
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
});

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
    
    if (view === 'list') {
        listView?.classList.remove('hidden');
        qaView?.classList.add('hidden');
    } else {
        listView?.classList.add('hidden');
        qaView?.classList.remove('hidden');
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
