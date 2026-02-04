import React from 'react'

type WebSocketChannel = 'positions' | 'alerts' | 'signals' | 'risk' | 'markets' | 'orders' | 'performance' | 'pnl' | 'strategy_status'

interface WebSocketMessage {
  channel: WebSocketChannel
  type: string
  data: any
  timestamp: number
}

type MessageCallback = (message: WebSocketMessage) => void

// Get WebSocket URL from environment or construct from API URL
function getWebSocketUrl(): string {
  // First check for explicit WS URL
  const wsUrl = import.meta.env.VITE_WS_URL
  if (wsUrl) {
    return wsUrl
  }
  
  // Try to construct from API URL
  const apiUrl = import.meta.env.VITE_API_URL
  if (apiUrl) {
    // Convert http(s) to ws(s)
    const wsProtocol = apiUrl.startsWith('https') ? 'wss' : 'ws'
    const baseUrl = apiUrl.replace(/^https?:\/\//, '').replace(/\/api$/, '')
    return `${wsProtocol}://${baseUrl}/ws`
  }
  
  // Development fallback
  if (typeof window !== 'undefined') {
    const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const host = window.location.host
    return `${protocol}://${host}/ws`
  }
  
  return 'ws://localhost:8000/ws'
}

class WebSocketService {
  private ws: WebSocket | null = null
  private subscribers: Map<WebSocketChannel, Set<MessageCallback>> = new Map()
  private reconnectAttempts = 0
  private maxReconnectAttempts = 5
  private reconnectDelay = 1000
  private url: string
  private isIntentionallyClosed = false

  constructor(url?: string) {
    this.url = url || getWebSocketUrl()
  }

  connect() {
    if (this.ws?.readyState === WebSocket.OPEN) {
      console.log('WebSocket already connected')
      return
    }

    this.isIntentionallyClosed = false

    try {
      this.ws = new WebSocket(this.url)

      this.ws.onopen = () => {
        console.log('WebSocket connected to', this.url)
        this.reconnectAttempts = 0
        
        // Resubscribe to all channels
        this.subscribers.forEach((_, channel) => {
          this.sendSubscribe(channel)
        })
      }

      this.ws.onmessage = (event) => {
        try {
          const message: WebSocketMessage = JSON.parse(event.data)
          this.handleMessage(message)
        } catch (error) {
          console.error('Failed to parse WebSocket message:', error)
        }
      }

      this.ws.onerror = (error) => {
        console.error('WebSocket error:', error)
      }

      this.ws.onclose = () => {
        console.log('WebSocket disconnected')
        this.ws = null
        
        if (!this.isIntentionallyClosed && this.reconnectAttempts < this.maxReconnectAttempts) {
          this.reconnectAttempts++
          console.log(`Attempting to reconnect (${this.reconnectAttempts}/${this.maxReconnectAttempts})...`)
          setTimeout(() => this.connect(), this.reconnectDelay * this.reconnectAttempts)
        }
      }
    } catch (error) {
      console.error('Failed to create WebSocket connection:', error)
    }
  }

  disconnect() {
    this.isIntentionallyClosed = true
    if (this.ws) {
      this.ws.close()
      this.ws = null
    }
    this.subscribers.clear()
  }

  subscribe(channel: WebSocketChannel, callback: MessageCallback): () => void {
    if (!this.subscribers.has(channel)) {
      this.subscribers.set(channel, new Set())
      this.sendSubscribe(channel)
    }

    this.subscribers.get(channel)!.add(callback)

    // Return unsubscribe function
    return () => {
      const channelSubscribers = this.subscribers.get(channel)
      if (channelSubscribers) {
        channelSubscribers.delete(callback)
        if (channelSubscribers.size === 0) {
          this.subscribers.delete(channel)
          this.sendUnsubscribe(channel)
        }
      }
    }
  }

  private sendSubscribe(channel: WebSocketChannel) {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({
        action: 'subscribe',
        channel,
      }))
    }
  }

  private sendUnsubscribe(channel: WebSocketChannel) {
    if (this.ws?.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({
        action: 'unsubscribe',
        channel,
      }))
    }
  }

  private handleMessage(message: WebSocketMessage) {
    const channelSubscribers = this.subscribers.get(message.channel)
    if (channelSubscribers) {
      channelSubscribers.forEach(callback => {
        try {
          callback(message)
        } catch (error) {
          console.error('Error in WebSocket message callback:', error)
        }
      })
    }
  }

  isConnected(): boolean {
    return this.ws?.readyState === WebSocket.OPEN
  }
}

// Singleton instance
export const websocketService = new WebSocketService()

// React hook for WebSocket subscriptions
export function useWebSocket(channel: WebSocketChannel, callback: MessageCallback) {
  const [isConnected, setIsConnected] = React.useState(false)

  React.useEffect(() => {
    // Connect if not already connected
    if (!websocketService.isConnected()) {
      websocketService.connect()
    }

    setIsConnected(websocketService.isConnected())

    // Subscribe to channel
    const unsubscribe = websocketService.subscribe(channel, callback)

    // Cleanup
    return () => {
      unsubscribe()
    }
  }, [channel, callback])

  return { isConnected }
}

// For non-React usage
export default websocketService
