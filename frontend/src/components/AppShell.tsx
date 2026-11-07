import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import type { Health } from "../api";
import type { Page } from "../domain";
import { pages } from "../domain";
import Icon from "./Icon";
import { containTab } from "./focus";
interface Props {
  page: Page;
  onNavigate: (page: Page) => void;
  fileName?: string;
  health: Health | null;
  connection: "loading" | "connected" | "offline";
  onReconnect: () => void;
  children: ReactNode;
  actions?: ReactNode;
}
export default function AppShell({
  page,
  onNavigate,
  fileName,
  health,
  connection,
  onReconnect,
  children,
  actions,
}: Props) {
  const [menu, setMenu] = useState(false);
  const [help, setHelp] = useState(false);
  const menuButton = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const helpButton = useRef<HTMLButtonElement>(null);
  const sidebarRef = useRef<HTMLElement>(null);
  const brandRef = useRef<HTMLButtonElement>(null);
  const helpOpener = useRef<HTMLButtonElement | null>(null);
  const connectedHealth = connection === "connected" ? health : null;
  useEffect(() => {
    if (!menu) return;
    brandRef.current?.focus();
    function key(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMenu(false);
        menuButton.current?.focus();
      } else containTab(event, sidebarRef.current);
    }
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [menu]);
  function restoreHelpFocus() {
    if (
      window.matchMedia("(max-width:760px)").matches &&
      helpOpener.current === helpButton.current
    )
      menuButton.current?.focus();
    else helpOpener.current?.focus();
  }
  useEffect(() => {
    if (help) dialogRef.current?.showModal();
    else dialogRef.current?.close();
  }, [help]);
  function closeMenu() {
    setMenu(false);
    menuButton.current?.focus();
  }
  return (
    <div className={`app-shell ${page === "workspace" ? "is-workspace" : ""}`}>
      <aside
        ref={sidebarRef}
        className={`sidebar ${menu ? "menu-open" : ""}`}
        aria-label="主导航"
      >
        <button
          ref={brandRef}
          className="brand"
          aria-label="澄景 DehazeLab"
          onClick={() => {
            onNavigate("workspace");
            closeMenu();
          }}
        >
          <svg
            className="brand-mark"
            width="32"
            height="32"
            viewBox="0 0 32 32"
            fill="none"
            aria-hidden="true"
          >
            <rect x="2" y="2" width="28" height="28" rx="7" fill="#147D73" />
            <path
              d="M8 23V9h16M8 23h16V9M8 19l5-5 4 4 4-6 3 5"
              stroke="white"
              strokeWidth="1.7"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <path d="M15 7v18" stroke="#147D73" strokeWidth="2.3" />
          </svg>
          <span>
            <strong>澄景</strong>
            <small>DehazeLab</small>
          </span>
        </button>
        <button
          className="icon-button nav-close"
          aria-label="关闭导航"
          onClick={closeMenu}
        >
          <Icon name="close" />
        </button>
        <nav>
          {(["workspace", "history", "models", "reports"] as const).map(
            (id) => (
              <button
                key={id}
                aria-label={pages[id]}
                className={`nav-item ${page === id ? "active" : ""}`}
                onClick={() => {
                  onNavigate(id);
                  closeMenu();
                }}
                aria-current={page === id ? "page" : undefined}
              >
                <Icon
                  name={
                    {
                      workspace: "image",
                      history: "history",
                      models: "grid",
                      reports: "chart",
                    }[id]
                  }
                />
                <span>{pages[id]}</span>
              </button>
            ),
          )}
        </nav>
        <button
          ref={helpButton}
          className="service-entry"
          onClick={(event) => {
            helpOpener.current = event.currentTarget;
            setMenu(false);
            setHelp(true);
          }}
        >
          <span className={`connection-dot ${connection}`} />
          <span>
            {connection === "loading"
              ? "正在连接"
              : connection === "offline"
                ? "服务未连接"
                : health?.worker_alive
                  ? "服务已连接"
                  : "处理服务异常"}
          </span>
          <Icon name="info" size={16} />
        </button>
      </aside>
      {menu && (
        <button
          className="nav-backdrop"
          aria-label="关闭导航"
          onClick={closeMenu}
        />
      )}
      <div className="app-main">
        <header className="app-toolbar">
          <div className="toolbar-title">
            <button
              ref={menuButton}
              className="icon-button mobile-menu-button"
              aria-label={menu ? "关闭导航" : "打开导航"}
              aria-expanded={menu}
              onClick={() => (menu ? closeMenu() : setMenu(true))}
            >
              <Icon name="menu" />
            </button>
            <h1>{pages[page]}</h1>
            {fileName && (
              <span className="toolbar-file" title={fileName}>
                {fileName}
              </span>
            )}
          </div>
          <div className="toolbar-actions">
            {actions}
            <button
              className="icon-button help-toggle"
              aria-label="运行状态与帮助"
              onClick={(event) => {
                helpOpener.current = event.currentTarget;
                setMenu(false);
                setHelp(true);
              }}
            >
              <Icon name="info" />
            </button>
          </div>
        </header>
        {children}
      </div>
      <dialog
        ref={dialogRef}
        className="help-dialog"
        onCancel={() => {
          setHelp(false);
        }}
        onClose={() => {
          setHelp(false);
          restoreHelpFocus();
        }}
      >
        <div className="dialog-header">
          <h2>运行状态与帮助</h2>
          <button
            className="icon-button"
            aria-label="关闭帮助"
            onClick={() => {
              setHelp(false);
            }}
          >
            <Icon name="close" />
          </button>
        </div>
        <dl className="details-list">
          <dt>服务连接</dt>
          <dd>
            {connection === "connected"
              ? "已连接"
              : connection === "loading"
                ? "正在连接"
                : "未连接"}
          </dd>
          <dt>运算设备</dt>
          <dd>
            {connectedHealth
              ? connectedHealth.device.toUpperCase()
              : health
                ? `上次连接：${health.device.toUpperCase()}`
                : "等待接口响应"}
          </dd>
          <dt>处理进程</dt>
          <dd>
            {connectedHealth
              ? connectedHealth.worker_alive
                ? "运行中"
                : "未运行"
              : connection === "loading"
                ? "等待接口响应"
                : "未确认"}
          </dd>
          <dt>神经模型</dt>
          <dd>
            {connectedHealth
              ? connectedHealth.neural_model_ready
                ? "权重已就绪"
                : "权重尚未就绪"
              : connection === "loading"
                ? "等待接口响应"
                : "未确认"}
          </dd>
          <dt>结果保留</dt>
          <dd>{health ? `${health.retention_days} 天` : "等待接口响应"}</dd>
        </dl>
        <p>取消在当前计算调用返回后生效。文件过期后需要重新上传。</p>
        <div className="dialog-actions">
          <button className="button" onClick={onReconnect}>
            <Icon name="refresh" size={16} />
            重新连接
          </button>
          <a className="button" href="/docs" target="_blank" rel="noreferrer">
            API 文档 ↗
          </a>
        </div>
      </dialog>
    </div>
  );
}
