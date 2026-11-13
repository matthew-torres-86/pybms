/**
 * Graphics Widget Manager
 * Handles widget rendering, data binding, and real-time updates
 */

class WidgetManager {
    constructor(canvasElement, graphicId) {
        this.canvas = canvasElement;
        this.graphicId = graphicId;
        this.ws = null;
        this.widgets = new Map(); // widget_id -> widget instance
        this.subscriptions = new Map(); // point_id -> Set of widget_ids
        this.dataCache = new Map(); // point_id -> current value
    }

    /**
     * Initialize the widget manager and connect WebSocket
     */
    async init() {
        this.connectWebSocket();
        this.canvas.style.position = 'relative';
        this.canvas.style.overflow = 'auto';
    }

    /**
     * Connect to WebSocket server
     */
    connectWebSocket() {
        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const url = `${protocol}//${window.location.host}/api/bacnet/ws/graphics/${this.graphicId}`;
        
        this.ws = new WebSocket(url);
        
        this.ws.onopen = () => {
            console.log('Widget WebSocket connected');
            this.resubscribeAll();
        };
        
        this.ws.onmessage = (event) => {
            const message = JSON.parse(event.data);
            
            if (message.type === 'point_update') {
                this.onPointUpdate(message.point_id, message.value, message.timestamp);
            }
        };
        
        this.ws.onerror = (error) => {
            console.error('WebSocket error:', error);
        };
        
        this.ws.onclose = () => {
            console.log('WebSocket disconnected, reconnecting...');
            setTimeout(() => this.connectWebSocket(), 3000);
        };
    }

    /**
     * Add a widget to the canvas
     */
    addWidget(config) {
        const widget = new Widget(config, this);
        this.widgets.set(config.id, widget);
        
        const element = widget.render();
        this.canvas.appendChild(element);
        
        if (config.point_binding) {
            this.subscribe(config.id, config.point_binding.point_id);
        }
        
        return widget;
    }

    /**
     * Remove a widget
     */
    removeWidget(widgetId) {
        const widget = this.widgets.get(widgetId);
        if (widget) {
            if (widget.config.point_binding) {
                this.unsubscribe(widgetId, widget.config.point_binding.point_id);
            }
            widget.element.remove();
            this.widgets.delete(widgetId);
        }
    }

    /**
     * Subscribe widget to point
     */
    subscribe(widgetId, pointId) {
        if (!this.subscriptions.has(pointId)) {
            this.subscriptions.set(pointId, new Set());
        }
        this.subscriptions.get(pointId).add(widgetId);
        
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
            this.ws.send(JSON.stringify({
                type: 'subscribe',
                point_id: pointId
            }));
        }
    }

    /**
     * Unsubscribe widget from point
     */
    unsubscribe(widgetId, pointId) {
        const subscribers = this.subscriptions.get(pointId);
        if (subscribers) {
            subscribers.delete(widgetId);
            
            if (subscribers.size === 0) {
                this.subscriptions.delete(pointId);
                
                if (this.ws && this.ws.readyState === WebSocket.OPEN) {
                    this.ws.send(JSON.stringify({
                        type: 'unsubscribe',
                        point_id: pointId
                    }));
                }
            }
        }
    }

    /**
     * Handle point update
     */
    onPointUpdate(pointId, value, timestamp) {
        this.dataCache.set(pointId, { value, timestamp });
        
        const subscribers = this.subscriptions.get(pointId);
        if (subscribers) {
            subscribers.forEach(widgetId => {
                const widget = this.widgets.get(widgetId);
                if (widget) {
                    widget.updateValue(value, timestamp);
                }
            });
        }
    }

    /**
     * Resubscribe all on reconnection
     */
    resubscribeAll() {
        this.subscriptions.forEach((widgets, pointId) => {
            if (this.ws && this.ws.readyState === WebSocket.OPEN) {
                this.ws.send(JSON.stringify({
                    type: 'subscribe',
                    point_id: pointId
                }));
            }
        });
    }

    /**
     * Write to BACnet point
     */
    async writePoint(pointId, value, priority = 10) {
        try {
            const parts = pointId.split(':');
            const response = await fetch('/api/bacnet/points/write', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    spec: {
                        address: parts[0],
                        obj_type: parts[1],
                        instance: parseInt(parts[2]),
                        prop: 'presentValue'
                    },
                    value,
                    priority
                })
            });
            
            if (!response.ok) throw new Error('Write failed');
            return await response.json();
        } catch (error) {
            console.error('Write error:', error);
            throw error;
        }
    }

    exportWidgets() {
        const widgets = [];
        this.widgets.forEach(widget => {
            widgets.push(widget.config);
        });
        return widgets;
    }

    importWidgets(widgetConfigs) {
        widgetConfigs.forEach(config => {
            this.addWidget(config);
        });
    }
}

/**
 * Individual Widget class
 */
class Widget {
    constructor(config, manager) {
        this.config = config;
        this.manager = manager;
        this.element = null;
        this.currentValue = null;
    }

    render() {
        const template = document.getElementById(`widget-${this.config.type}`);
        if (!template) {
            console.error(`No template for widget type: ${this.config.type}`);
            return;
        }
        
        this.element = template.content.cloneNode(true).querySelector('.widget');
        this.element.style.left = `${this.config.x}px`;
        this.element.style.top = `${this.config.y}px`;
        this.element.style.width = `${this.config.width}px`;
        this.element.style.height = `${this.config.height}px`;
        this.element.id = `widget-${this.config.id}`;
        this.element.dataset.widgetId = this.config.id;
        
        const titleEl = this.element.querySelector('.widget-title');
        if (titleEl) titleEl.textContent = this.config.title;
        
        this.setupWidget();
        return this.element;
    }

    setupWidget() {
        switch (this.config.type) {
            case 'value_display':
                this.setupValueDisplay();
                break;
            case 'gauge':
                this.setupGauge();
                break;
            case 'status_light':
                this.setupStatusLight();
                break;
            case 'toggle':
                this.setupToggle();
                break;
            case 'slider':
                this.setupSlider();
                break;
            case 'setpoint':
                this.setupSetpoint();
                break;
        }
    }

    setupValueDisplay() {
        const config = this.config.config || {};
        const unitEl = this.element.querySelector('.value-display-unit');
        if (unitEl) unitEl.textContent = config.unit || '';
    }

    setupGauge() {
        const config = this.config.config || {};
        this.gaugeMin = config.min_value || 0;
        this.gaugeMax = config.max_value || 100;
    }

    setupStatusLight() {
        if (this.config.point_binding?.writable) {
            const light = this.element.querySelector('.status-light');
            light.style.cursor = 'pointer';
            light.addEventListener('click', () => this.toggleStatus());
        }
    }

    setupToggle() {
        const input = this.element.querySelector('.toggle-input');
        input.addEventListener('change', () => {
            this.writeToggle(input.checked);
        });
    }

    setupSlider() {
        const config = this.config.config || {};
        const slider = this.element.querySelector('.slider-input');
        
        slider.min = config.min_value || 0;
        slider.max = config.max_value || 100;
        slider.step = config.step || 1;
        
        slider.addEventListener('input', () => {
            const valueEl = this.element.querySelector('.slider-value');
            valueEl.textContent = `${slider.value} ${config.unit || ''}`;
        });
        
        slider.addEventListener('change', () => {
            this.writeValue(parseFloat(slider.value));
        });
    }

    setupSetpoint() {
        const config = this.config.config || {};
        const input = this.element.querySelector('.setpoint-input');
        const minusBtn = this.element.querySelector('[data-action="minus"]');
        const plusBtn = this.element.querySelector('[data-action="plus"]');
        
        input.min = config.min_value || 0;
        input.max = config.max_value || 100;
        input.step = config.step || 1;
        
        minusBtn.addEventListener('click', () => {
            input.value = Math.max(input.min, parseFloat(input.value) - (config.step || 1));
        });
        
        plusBtn.addEventListener('click', () => {
            input.value = Math.min(input.max, parseFloat(input.value) + (config.step || 1));
        });
        
        input.addEventListener('change', () => {
            this.writeSetpoint(parseFloat(input.value));
        });
    }

    updateValue(value, timestamp) {
        this.currentValue = value;
        
        switch (this.config.type) {
            case 'value_display':
                this.updateValueDisplay(value);
                break;
            case 'gauge':
                this.updateGauge(value);
                break;
            case 'status_light':
                this.updateStatusLight(value);
                break;
            case 'toggle':
                this.updateToggle(value);
                break;
            case 'slider':
                this.updateSlider(value);
                break;
        }
    }

    updateValueDisplay(value) {
        const config = this.config.config || {};
        const decimals = config.decimal_places || 1;
        const displayValue = typeof value === 'number' 
            ? value.toFixed(decimals) 
            : value;
        
        const valueEl = this.element.querySelector('.value-display-value');
        if (valueEl) valueEl.textContent = displayValue;
    }

    updateGauge(value) {
        if (typeof value !== 'number') return;
        
        const percentage = ((value - this.gaugeMin) / (this.gaugeMax - this.gaugeMin)) * 100;
        const angle = (percentage / 100) * 180 - 90;
        
        const needle = this.element.querySelector('.gauge-needle');
        if (needle) {
            needle.style.transform = `rotate(${angle}deg)`;
        }
        
        const valueEl = this.element.querySelector('.gauge-value');
        if (valueEl) valueEl.textContent = value.toFixed(1);
    }

    updateStatusLight(value) {
        const light = this.element.querySelector('.status-light');
        const text = this.element.querySelector('.status-text');
        const config = this.config.config || {};
        
        const isOn = Boolean(value);
        light.classList.toggle('on', isOn);
        text.textContent = isOn ? config.on_text : config.off_text;
    }

    updateToggle(value) {
        const input = this.element.querySelector('.toggle-input');
        input.checked = Boolean(value);
        
        const config = this.config.config || {};
        const text = this.element.querySelector('.toggle-text');
        text.textContent = Boolean(value) ? config.on_text : config.off_text;
    }

    updateSlider(value) {
        const input = this.element.querySelector('.slider-input');
        input.value = value;
        
        const config = this.config.config || {};
        const valueEl = this.element.querySelector('.slider-value');
        valueEl.textContent = `${value} ${config.unit || ''}`;
    }

    async writeValue(value) {
        if (!this.config.point_binding?.writable) {
            console.warn('Point not writable');
            return;
        }
        
        try {
            await this.manager.writePoint(
                this.config.point_binding.point_id,
                value,
                (this.config.config || {}).priority || 10
            );
        } catch (error) {
            console.error('Write error:', error);
        }
    }

    async writeToggle(isOn) {
        await this.writeValue(isOn ? 1 : 0);
    }

    async writeSetpoint(value) {
        const config = this.config.config || {};
        if (config.require_confirm) {
            if (!confirm(`Set to ${value}?`)) return;
        }
        await this.writeValue(value);
    }

    async toggleStatus() {
        await this.writeValue(this.currentValue ? 0 : 1);
    }
}

window.WidgetManager = WidgetManager;
window.Widget = Widget;
