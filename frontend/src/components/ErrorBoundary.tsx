import { Component, type ErrorInfo, type ReactNode } from "react";

interface Props {
  children: ReactNode;
}

interface State {
  error: Error | null;
}

/** Last-resort guard around the dashboard body: a crash becomes a styled panel with Retry. */
export default class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.error("ARGUS UI crashed:", error, info.componentStack);
  }

  private readonly retry = (): void => {
    this.setState({ error: null });
  };

  render(): ReactNode {
    const { error } = this.state;
    if (error === null) return this.props.children;
    return (
      <div className="crash-panel" role="alert">
        <h2>The dashboard hit an unexpected error</h2>
        <p className="crash-message">{error.message || String(error)}</p>
        <button type="button" className="btn confirm" onClick={this.retry}>
          Retry
        </button>
      </div>
    );
  }
}
