import './LoadingState.css'

interface LoadingStateProps {
  message?: string
  size?: 'small' | 'medium' | 'large'
}

export default function LoadingState({ message = 'Loading...', size = 'medium' }: LoadingStateProps) {
  return (
    <div className={`loading-state loading-state-${size}`}>
      <div className="loading-spinner"></div>
      <p className="loading-message">{message}</p>
    </div>
  )
}
