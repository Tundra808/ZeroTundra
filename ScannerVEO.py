#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Page Scanner v5.1 — интерактивный инспектор
- Вызов по Shift, перетаскивание панели и карточки
- Копирование локатора и полного HTML
- Автовосстановление при навигации с уведомлением
- Минималистичное меню, только инспектор
"""

import asyncio
import sys
import traceback
from playwright.async_api import async_playwright, Page, TimeoutError as PlaywrightTimeoutError

# ------------------------------------------------------------
# ГЕНЕРАТОР ЛОКАТОРОВ (JS)
# ------------------------------------------------------------
def generate_locator_function_js() -> str:
    return """
    (function(element) {
        function getAriaRole(element) {
            const explicit = element.getAttribute('role');
            if (explicit) return explicit;
            const tag = element.tagName;
            if (tag === 'BUTTON') return 'button';
            if (tag === 'A' && element.hasAttribute('href')) return 'link';
            if (tag === 'INPUT') {
                const type = element.type;
                if (type === 'text' || type === 'password' || type === 'email') return 'textbox';
                if (type === 'checkbox') return 'checkbox';
                if (type === 'radio') return 'radio';
                return 'input';
            }
            if (tag === 'TEXTAREA') return 'textbox';
            if (tag === 'SELECT') return 'combobox';
            return 'generic';
        }

        function getName(element) {
            if (element.textContent.trim()) return element.textContent.trim();
            if (element.value) return element.value;
            if (element.getAttribute('aria-label')) return element.getAttribute('aria-label');
            if (element.title) return element.title;
            if (element.id) {
                const label = document.querySelector(`label[for="${element.id}"]`);
                if (label) return label.textContent.trim();
            }
            return '';
        }

        const testId = element.getAttribute('data-testid') || element.getAttribute('data-test-id') || element.id || '';
        if (testId && /^[a-zA-Z][\\w-]*$/.test(testId) && !/\\d{5,}/.test(testId)) {
            return `page.get_by_test_id("${testId}")`;
        }

        const role = getAriaRole(element);
        const name = getName(element);
        if (role !== 'generic' && name) {
            return `page.get_by_role("${role}", name="${name.replace(/"/g, '\\"')}")`;
        }

        const label = (() => {
            if (element.tagName === 'LABEL') return element.textContent.trim();
            if (element.id) {
                const lab = document.querySelector(`label[for="${element.id}"]`);
                if (lab) return lab.textContent.trim();
            }
            let parent = element.parentElement;
            while (parent && parent.tagName !== 'LABEL') parent = parent.parentElement;
            return parent ? parent.textContent.trim() : '';
        })();
        if (label) {
            return `page.get_by_label("${label.replace(/"/g, '\\"')}")`;
        }

        const placeholder = element.getAttribute('placeholder') || '';
        if (placeholder) {
            return `page.get_by_placeholder("${placeholder.replace(/"/g, '\\"')}")`;
        }

        return '—';
    })
    """

# ------------------------------------------------------------
# ИНСПЕКТОР
# ------------------------------------------------------------
class Inspector:
    INSPECTOR_CSS = """
    /* Панель управления */
    #__scanner-control-panel {
        position: fixed; top: 20px; right: 20px; z-index: 2147483647;
        background: #2c3e50; color: white; padding: 0; border-radius: 8px;
        font-family: Arial, sans-serif; box-shadow: 0 4px 12px rgba(0,0,0,0.4);
        pointer-events: auto; max-width: 300px; min-width: 200px;
        display: flex; flex-direction: column;
    }
    #__scanner-control-header {
        cursor: move; padding: 10px 12px; background: #1e2b38;
        border-radius: 8px 8px 0 0; display: flex;
        justify-content: space-between; align-items: center;
        user-select: none;
    }
    #__scanner-control-header h3 {
        margin: 0; font-size: 16px; font-weight: 600;
    }
    #__scanner-close-btn {
        background: none; border: none; color: #ccc;
        font-size: 20px; cursor: pointer; padding: 0 4px;
    }
    #__scanner-close-btn:hover { color: white; }
    #__scanner-control-body {
        padding: 12px;
    }
    #__scanner-control-panel button {
        background: #3498db; color: white; border: none; padding: 8px 12px;
        border-radius: 4px; cursor: pointer; font-size: 14px;
        width: 100%; margin: 4px 0; transition: background 0.2s;
    }
    #__scanner-control-panel button:hover { background: #2980b9; }
    #__scanner-control-panel button.active {
        background: #e67e22;
    }
    #__scanner-control-panel button.active:hover { background: #d35400; }
    #__scanner-count {
        font-weight: bold; color: #f1c40f; margin-left: 4px;
    }

    /* Карточка элемента */
    #__scanner-element-panel {
        position: fixed; z-index: 2147483646; background: white;
        border: 2px solid #3498db; border-radius: 8px; padding: 12px;
        font-family: Arial, sans-serif; font-size: 13px; max-width: 500px;
        box-shadow: 0 4px 12px rgba(0,0,0,0.3); pointer-events: auto;
    }
    #__scanner-panel-header {
        cursor: move; padding: 8px 12px; background: #f0f0f0;
        border-radius: 6px 6px 0 0; margin: -12px -12px 8px -12px;
        border-bottom: 1px solid #ddd; display: flex;
        justify-content: space-between; align-items: center;
        user-select: none;
    }
    #__scanner-element-panel pre {
        background: #f1f1f1; padding: 8px; border-radius: 4px;
        overflow-x: auto; margin: 6px 0; font-size: 12px;
        white-space: pre-wrap; word-wrap: break-word;
    }
    #__scanner-element-panel .html-block {
        background: #2d2d2d; color: #f8f8f2; padding: 8px;
        border-radius: 4px; overflow-x: auto; max-height: 200px;
        font-family: monospace; font-size: 12px; margin: 6px 0;
        white-space: pre-wrap; word-wrap: break-word;
    }
    #__scanner-element-panel button {
        background: #3498db; color: white; border: none;
        padding: 6px 12px; border-radius: 4px; cursor: pointer;
        font-size: 12px; margin-right: 4px;
    }
    #__scanner-element-panel button:hover { background: #2980b9; }
    #__scanner-element-panel .copy-success {
        background: #27ae60 !important;
    }

    /* Подсветка элемента */
    .__scanner-highlight-temp {
        outline: 3px solid gold !important; outline-offset: 2px !important;
        position: relative !important; z-index: 2147483647 !important;
        box-shadow: 0 0 10px gold !important;
    }
    """

    @classmethod
    async def activate(cls, page: Page) -> None:
        """Внедряет инспектор в страницу."""
        try:
            # Стили
            await page.evaluate(f"""
                () => {{
                    const style = document.createElement('style');
                    style.textContent = `{cls.INSPECTOR_CSS}`;
                    style.id = '__scanner-injected-styles';
                    document.head.appendChild(style);
                }}
            """)

            locator_function = generate_locator_function_js()
            inspector_js = """
            (function() {
                // Защита от повторной активации
                if (window.__scannerActive === true) {
                    if (window.__scannerCleanup) window.__scannerCleanup();
                    return;
                }

                // Состояние инспектора
                let state = {
                    isInspecting: false,
                    currentHighlight: null,
                    elementPanel: null,
                    lastMouseMoveTime: 0,
                    lastMouseX: 0,
                    lastMouseY: 0,
                    isActive: true,
                    // Для перетаскивания панели управления
                    isDraggingPanel: false,
                    panelDragOffsetX: 0,
                    panelDragOffsetY: 0,
                    // Для перетаскивания карточки
                    isDraggingCard: false,
                    cardDragOffsetX: 0,
                    cardDragOffsetY: 0
                };
                window.__scannerState = state;
                window.__scannerActive = true;

                const generateLocator = """ + locator_function + """;

                // ---- Вспомогательные функции ---------------------------------
                function isElementVisible(element) {
                    try {
                        const rect = element.getBoundingClientRect();
                        if (rect.width <= 0 || rect.height <= 0) return false;
                        const style = window.getComputedStyle(element);
                        if (style.display === 'none' || style.visibility === 'hidden') return false;
                        return true;
                    } catch(e) { return false; }
                }

                function matchesFilters(element) {
                    if (!state.isActive) return false;
                    const allCheck = document.getElementById('__filter-all');
                    if (allCheck && allCheck.checked) return true;
                    const showButtons = document.getElementById('__filter-buttons')?.checked || false;
                    const showInputs = document.getElementById('__filter-inputs')?.checked || false;
                    const showText = document.getElementById('__filter-text')?.checked || false;
                    const showDivs = document.getElementById('__filter-divs')?.checked || false;
                    const tag = element.tagName.toLowerCase();
                    if (showButtons && ['button','input','select','textarea','a'].includes(tag)) return true;
                    if (showInputs && ['input','select','textarea'].includes(tag)) return true;
                    if (showText && ['span','div','p','h1','h2','h3','h4','h5','h6','li','td','th'].includes(tag)) return true;
                    if (showDivs && tag === 'div') return true;
                    if (!showButtons && !showInputs && !showText && !showDivs) return true;
                    return false;
                }

                function countInteractiveElements() {
                    if (!state.isActive) return;
                    try {
                        let count = 0;
                        document.querySelectorAll('*').forEach(el => {
                            if (isElementVisible(el) && matchesFilters(el)) count++;
                        });
                        const counter = document.getElementById('__scanner-count');
                        if (counter) counter.textContent = count;
                    } catch(e) {}
                }

                window.__updateFilters = function() {
                    if (!state.isActive) return;
                    if (state.currentHighlight) {
                        state.currentHighlight.classList.remove('__scanner-highlight-temp');
                        state.currentHighlight = null;
                    }
                    setTimeout(countInteractiveElements, 50);
                };

                // ---- Переключение режима инспекции --------------------------
                window.__toggleInspect = function() {
                    if (!state.isActive) return;
                    state.isInspecting = !state.isInspecting;
                    const btn = document.getElementById('__scanner-toggle-btn');
                    if (btn) {
                        btn.textContent = state.isInspecting ? '⏹️ Остановить' : '▶️ Начать';
                        btn.classList.toggle('active', state.isInspecting);
                    }
                    if (!state.isInspecting && state.currentHighlight) {
                        state.currentHighlight.classList.remove('__scanner-highlight-temp');
                        state.currentHighlight = null;
                    }
                };

                // ---- Показать карточку элемента -----------------------------
                function showElementPanel(element, mouseX, mouseY) {
                    if (!state.isActive) return;
                    try {
                        if (state.elementPanel) state.elementPanel.remove();

                        const locator = generateLocator(element);
                        // Полный HTML для копирования
                        const fullHTML = element.outerHTML || '';
                        // Отображаемый фрагмент (до 5000 символов)
                        const displayHTML = fullHTML.length > 5000 ? fullHTML.substring(0, 5000) + '…' : fullHTML;
                        const escapedDisplayHTML = displayHTML.replace(/</g,'&lt;').replace(/>/g,'&gt;');
                        const elementText = (element.textContent || '').trim().substring(0, 100);

                        const panel = document.createElement('div');
                        panel.id = '__scanner-element-panel';
                        panel.innerHTML = `
                            <div id="__scanner-panel-header">
                                <span style="font-weight: bold;">🔍 Элемент</span>
                                <span style="color: #666; font-size: 11px;">🖱️ Тащите</span>
                            </div>
                            <p style="margin:4px 0;"><strong>Тег:</strong> ${element.tagName.toLowerCase()}</p>
                            <p style="margin:4px 0;"><strong>ID:</strong> ${element.id || '—'}</p>
                            <p style="margin:4px 0;"><strong>Класс:</strong> ${element.className || '—'}</p>
                            <p style="margin:4px 0;"><strong>Текст:</strong> ${elementText || '—'}</p>
                            <p style="margin:4px 0;"><strong>Локатор:</strong></p>
                            <pre id="__scanner-locator">${locator}</pre>
                            <div style="display: flex; gap: 6px; margin-top: 8px;">
                                <button id="__scanner-copy-locator-btn" style="flex: 1;">📋 Копировать локатор</button>
                                <button id="__scanner-copy-html-btn" style="flex: 1;">📋 Копировать HTML</button>
                            </div>
                            <p style="margin:8px 0 4px 0;"><strong>HTML (фрагмент):</strong></p>
                            <div class="html-block">${escapedDisplayHTML}</div>
                        `;

                        panel.style.left = mouseX + 'px';
                        panel.style.top = mouseY + 'px';
                        document.body.appendChild(panel);
                        state.elementPanel = panel;

                        // Копирование локатора
                        document.getElementById('__scanner-copy-locator-btn').onclick = function() {
                            navigator.clipboard.writeText(locator).then(() => {
                                const btn = this;
                                btn.textContent = '✅ Скопировано!';
                                btn.classList.add('copy-success');
                                setTimeout(() => {
                                    btn.textContent = '📋 Копировать локатор';
                                    btn.classList.remove('copy-success');
                                }, 1500);
                            }).catch(err => {
                                alert('Не удалось скопировать локатор: ' + err);
                            });
                        };

                        // Копирование полного HTML
                        document.getElementById('__scanner-copy-html-btn').onclick = function() {
                            navigator.clipboard.writeText(fullHTML).then(() => {
                                const btn = this;
                                btn.textContent = '✅ Скопировано!';
                                btn.classList.add('copy-success');
                                setTimeout(() => {
                                    btn.textContent = '📋 Копировать HTML';
                                    btn.classList.remove('copy-success');
                                }, 1500);
                            }).catch(err => {
                                alert('Не удалось скопировать HTML: ' + err);
                            });
                        };

                        // Перетаскивание карточки
                        const header = document.getElementById('__scanner-panel-header');
                        if (header) {
                            header.addEventListener('mousedown', function(e) {
                                e.preventDefault();
                                state.isDraggingCard = true;
                                const rect = panel.getBoundingClientRect();
                                state.cardDragOffsetX = e.clientX - rect.left;
                                state.cardDragOffsetY = e.clientY - rect.top;
                                panel.style.cursor = 'grabbing';
                            });
                        }

                        // Закрытие по клику вне или Escape
                        function closeOnClickOutside(e) {
                            if (state.elementPanel && !state.elementPanel.contains(e.target)) {
                                state.elementPanel.remove();
                                state.elementPanel = null;
                                document.removeEventListener('click', closeOnClickOutside);
                                document.removeEventListener('keydown', closeOnEscape);
                            }
                        }
                        function closeOnEscape(e) {
                            if (e.key === 'Escape' && state.elementPanel) {
                                state.elementPanel.remove();
                                state.elementPanel = null;
                                document.removeEventListener('click', closeOnClickOutside);
                                document.removeEventListener('keydown', closeOnEscape);
                            }
                        }
                        setTimeout(() => {
                            document.addEventListener('click', closeOnClickOutside);
                            document.addEventListener('keydown', closeOnEscape);
                        }, 100);

                    } catch(e) {}
                }

                // ---- Обработчики событий ------------------------------------
                window.__scannerMouseMoveHandler = function(e) {
                    if (!state.isActive || !state.isInspecting) return;

                    state.lastMouseX = e.clientX;
                    state.lastMouseY = e.clientY;

                    const now = Date.now();
                    if (now - state.lastMouseMoveTime < 30) return;
                    state.lastMouseMoveTime = now;

                    if (e.target.closest('#__scanner-control-panel') || e.target.closest('#__scanner-element-panel')) {
                        if (state.currentHighlight) {
                            state.currentHighlight.classList.remove('__scanner-highlight-temp');
                            state.currentHighlight = null;
                        }
                        return;
                    }

                    let element = e.target;
                    while (element && element !== document.body) {
                        if (element.nodeType === Node.ELEMENT_NODE &&
                            isElementVisible(element) &&
                            matchesFilters(element)) {
                            if (state.currentHighlight && state.currentHighlight !== element) {
                                state.currentHighlight.classList.remove('__scanner-highlight-temp');
                            }
                            element.classList.add('__scanner-highlight-temp');
                            state.currentHighlight = element;
                            break;
                        }
                        element = element.parentElement;
                    }
                };

                // Перетаскивание панели управления и карточки
                window.__scannerGlobalMouseMoveHandler = function(e) {
                    // Перетаскивание панели управления
                    if (state.isDraggingPanel && state.controlPanel) {
                        e.preventDefault();
                        state.controlPanel.style.left = (e.clientX - state.panelDragOffsetX) + 'px';
                        state.controlPanel.style.top = (e.clientY - state.panelDragOffsetY) + 'px';
                    }
                    // Перетаскивание карточки элемента
                    if (state.isDraggingCard && state.elementPanel) {
                        e.preventDefault();
                        state.elementPanel.style.left = (e.clientX - state.cardDragOffsetX) + 'px';
                        state.elementPanel.style.top = (e.clientY - state.cardDragOffsetY) + 'px';
                    }
                };

                window.__scannerGlobalMouseUpHandler = function(e) {
                    if (state.isDraggingPanel) {
                        state.isDraggingPanel = false;
                        if (state.controlPanel) {
                            state.controlPanel.style.cursor = 'default';
                        }
                    }
                    if (state.isDraggingCard) {
                        state.isDraggingCard = false;
                        if (state.elementPanel) {
                            state.elementPanel.style.cursor = 'default';
                        }
                    }
                };

                window.__scannerKeyDownHandler = function(e) {
                    if (!state.isActive || !state.isInspecting || !state.currentHighlight) return;
                    if (e.key === 'Shift' || e.keyCode === 16) {
                        e.preventDefault();
                        e.stopPropagation();
                        showElementPanel(state.currentHighlight, state.lastMouseX, state.lastMouseY);
                    }
                };

                // ---- Создание панели управления (перетаскиваемой) ----------
                const panel = document.createElement('div');
                panel.id = '__scanner-control-panel';
                panel.innerHTML = `
                    <div id="__scanner-control-header">
                        <h3>👁️ Page Scanner</h3>
                        <button id="__scanner-close-btn" title="Закрыть инспектор">✕</button>
                    </div>
                    <div id="__scanner-control-body">
                        <p style="margin:0 0 8px 0; display: flex; align-items: center;">
                            <span>Элементов:</span>
                            <span id="__scanner-count" style="margin-left:4px;">0</span>
                        </p>
                        <div style="margin:8px 0; border-top:1px solid #3a5a6a; padding-top:8px;">
                            <label style="display:block; margin:2px 0;">
                                <input type="checkbox" id="__filter-buttons" checked> Кнопки
                            </label>
                            <label style="display:block; margin:2px 0;">
                                <input type="checkbox" id="__filter-inputs" checked> Поля ввода
                            </label>
                            <label style="display:block; margin:2px 0;">
                                <input type="checkbox" id="__filter-text" checked> Текстовые
                            </label>
                            <label style="display:block; margin:2px 0;">
                                <input type="checkbox" id="__filter-divs" checked> DIV
                            </label>
                            <label style="display:block; margin:2px 0;">
                                <input type="checkbox" id="__filter-all"> Показать все
                            </label>
                        </div>
                        <button id="__scanner-toggle-btn" style="margin-top:8px;">▶️ Начать инспекцию</button>
                    </div>
                `;
                document.body.appendChild(panel);
                state.controlPanel = panel;

                // Перетаскивание панели за заголовок
                const header = document.getElementById('__scanner-control-header');
                if (header) {
                    header.addEventListener('mousedown', function(e) {
                        e.preventDefault();
                        state.isDraggingPanel = true;
                        const rect = panel.getBoundingClientRect();
                        state.panelDragOffsetX = e.clientX - rect.left;
                        state.panelDragOffsetY = e.clientY - rect.top;
                        panel.style.cursor = 'grabbing';
                    });
                }

                // Закрытие инспектора
                document.getElementById('__scanner-close-btn').addEventListener('click', function() {
                    if (window.__scannerCleanup) window.__scannerCleanup();
                });

                // Обработчики фильтров
                document.getElementById('__filter-all').addEventListener('change', function() {
                    const checked = this.checked;
                    document.getElementById('__filter-buttons').checked = false;
                    document.getElementById('__filter-inputs').checked = false;
                    document.getElementById('__filter-text').checked = false;
                    document.getElementById('__filter-divs').checked = false;
                    window.__updateFilters();
                });

                ['__filter-buttons','__filter-inputs','__filter-text','__filter-divs'].forEach(id => {
                    document.getElementById(id).addEventListener('change', function() {
                        if (this.checked) document.getElementById('__filter-all').checked = false;
                        window.__updateFilters();
                    });
                });

                // Кнопка старт/стоп
                document.getElementById('__scanner-toggle-btn').addEventListener('click', window.__toggleInspect);

                // Глобальные обработчики
                document.addEventListener('mousemove', window.__scannerMouseMoveHandler);
                document.addEventListener('mousemove', window.__scannerGlobalMouseMoveHandler);
                document.addEventListener('mouseup', window.__scannerGlobalMouseUpHandler);
                document.addEventListener('keydown', window.__scannerKeyDownHandler);

                // Наблюдатель за изменениями DOM
                const observer = new MutationObserver(() => setTimeout(countInteractiveElements, 300));
                observer.observe(document.body, {
                    childList: true,
                    subtree: true,
                    attributes: true,
                    attributeFilter: ['style', 'class', 'hidden', 'aria-hidden', 'aria-expanded']
                });

                // Очистка
                window.__scannerCleanup = function() {
                    state.isActive = false;
                    if (state.controlPanel) state.controlPanel.remove();
                    if (state.elementPanel) state.elementPanel.remove();
                    document.querySelectorAll('.__scanner-highlight-temp').forEach(el => {
                        el.classList.remove('__scanner-highlight-temp');
                    });
                    document.removeEventListener('mousemove', window.__scannerMouseMoveHandler);
                    document.removeEventListener('mousemove', window.__scannerGlobalMouseMoveHandler);
                    document.removeEventListener('mouseup', window.__scannerGlobalMouseUpHandler);
                    document.removeEventListener('keydown', window.__scannerKeyDownHandler);
                    document.querySelectorAll('style[id*="__scanner"]').forEach(s => s.remove());
                    observer.disconnect();
                    delete window.__scannerState;
                    delete window.__scannerActive;
                    delete window.__scannerMouseMoveHandler;
                    delete window.__scannerGlobalMouseMoveHandler;
                    delete window.__scannerGlobalMouseUpHandler;
                    delete window.__scannerKeyDownHandler;
                    delete window.__scannerCleanup;
                    delete window.__updateFilters;
                    delete window.__toggleInspect;
                    console.log('👁️ Page Scanner: инспектор отключён');
                };

                countInteractiveElements();
                console.log('👁️ Page Scanner: инспектор активирован (Shift + перетаскивание)');
            })();
            """
            await page.evaluate(inspector_js)
            print("👁️ Инспектор активирован (Shift — информация, перетаскивание панели/карточки)")

        except Exception as e:
            print(f"⚠️ Ошибка активации инспектора: {e}")

# ------------------------------------------------------------
# УПРАВЛЕНИЕ БРАУЗЕРОМ
# ------------------------------------------------------------
class BrowserManager:
    def __init__(self, headless: bool = False):
        self.headless = headless
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None

    async def start(self) -> None:
        """Запускает браузер и открывает пустую страницу."""
        self.playwright = await async_playwright().start()
        self.browser = await self.playwright.chromium.launch(headless=self.headless)
        self.context = await self.browser.new_context()
        self.page = await self.context.new_page()

    async def close(self) -> None:
        """Закрывает браузер и освобождает ресурсы."""
        if self.browser:
            await self.browser.close()
        if self.playwright:
            await self.playwright.stop()

    async def wait_for_page_ready(self, timeout_ms: int = 30000) -> bool:
        """Ожидает полной загрузки страницы (networkidle)."""
        try:
            await self.page.wait_for_load_state('networkidle', timeout=timeout_ms)
            await asyncio.sleep(0.5)
            return True
        except PlaywrightTimeoutError:
            print("⚠️ Таймаут загрузки страницы")
            return False
        except Exception as e:
            print(f"⚠️ Ошибка ожидания загрузки: {e}")
            return False

# ------------------------------------------------------------
# ИНТЕРАКТИВНОЕ МЕНЮ
# ------------------------------------------------------------
async def run_interactive_mode(browser: BrowserManager) -> None:
    """Основной цикл меню."""
    # Флаг активности инспектора (на уровне Python)
    inspector_was_active = False

    # Обработчик навигации для автоматического восстановления инспектора
    async def on_navigation(frame):
        nonlocal inspector_was_active
        if frame == browser.page.main_frame:
            # Проверяем, был ли инспектор активен ДО навигации
            if inspector_was_active:
                print("🔄 Обнаружена навигация, перезапускаем инспектор...")
                try:
                    # Показываем уведомление в браузере
                    await browser.page.evaluate("alert('🔄 Page Scanner: загрузка инспектора... Пожалуйста, подождите.');")
                except:
                    pass
                await asyncio.sleep(0.5)
                await Inspector.activate(browser.page)
            # После загрузки обновляем флаг, проверив реальное состояние
            try:
                active = await browser.page.evaluate("() => window.__scannerActive === true")
            except:
                active = False
            inspector_was_active = active

    # Подписываемся на события навигации
    browser.page.on('framenavigated', on_navigation)

    print("\n🚀 Браузер открыт. Перейдите на нужный сайт вручную.")
    print("   Инспектор будет автоматически восстановлен при смене страницы.\n")

    while True:
        print("=" * 60)
        print("МЕНЮ PAGE SCANNER")
        print("1. Активировать инспектор")
        print("2. Обновить текущую страницу")
        print("3. Выйти")
        choice = input("Выберите действие (1-3): ").strip()

        if choice == "1":
            await Inspector.activate(browser.page)
            # Обновляем флаг
            inspector_was_active = True
            input("✅ Инспектор активирован. Нажмите Enter для продолжения...")

        elif choice == "2":
            print("🔄 Обновление страницы...")
            try:
                await browser.page.reload(timeout=8000)
                await browser.wait_for_page_ready()
                # Восстановление инспектора, если был активен
                if inspector_was_active:
                    await Inspector.activate(browser.page)
            except Exception as e:
                print(f"⚠️ Ошибка при обновлении: {e}")
            input("Нажмите Enter...")

        elif choice == "3":
            print("👋 Завершение работы...")
            break
        else:
            print("⚠️ Неверный ввод. Введите 1, 2 или 3.")

# ------------------------------------------------------------
# ТОЧКА ВХОДА
# ------------------------------------------------------------
async def main():
    print("🟢 Page Scanner v5.1 — запуск...")
    browser = BrowserManager(headless=False)
    try:
        await browser.start()
        await run_interactive_mode(browser)
    except KeyboardInterrupt:
        print("\n👋 Прервано пользователем.")
    except Exception as e:
        print("❌ Ошибка в main:")
        traceback.print_exc()
        input("Нажмите Enter, чтобы закрыть...")
    finally:
        await browser.close()
        print("👋 Браузер закрыт.")

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n👋 Выход.")
    except Exception as e:
        print("❌ Необработанное исключение:")
        traceback.print_exc()
        input("Нажмите Enter...")