import React from "react";

interface State {
  hasError: boolean;
  message: string;
}

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  state: State = { hasError: false, message: "" };

  static getDerivedStateFromError(error: Error): State {
    return { hasError: true, message: error?.message || "页面渲染出现异常" };
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="consent-shell">
          <div className="consent-box" style={{ maxWidth: 480, textAlign: "center" }}>
            <h2 style={{ fontSize: 18, fontWeight: 600 }}>界面加载遇到一点问题</h2>
            <p style={{ fontSize: 13.5, color: "var(--muted)" }}>{this.state.message}</p>
            <div style={{ display: "flex", justifyContent: "center", gap: 10 }}>
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => window.location.reload()}
              >
                刷新重试
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
