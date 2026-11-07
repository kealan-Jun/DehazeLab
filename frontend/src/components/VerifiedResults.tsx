import { decodeReport, modelNames } from "../domain";

export default function VerifiedResults({
  summary,
}: {
  summary: Record<string, unknown>;
}) {
  const rows = Array.isArray(summary.quality_and_cost)
    ? summary.quality_and_cost.map(decodeReport)
    : [];
  if (summary.research_state !== "verified_final_results" || rows.length !== 8)
    return null;
  const format = (v: unknown, digits = 3) =>
    typeof v === "number" && Number.isFinite(v) ? v.toFixed(digits) : "不适用";
  const quality = (v: unknown, digits: number) => {
    const value = decodeReport(v);
    return `${format(value.mean, digits)}${typeof value.std_ddof1 === "number" ? ` ± ${format(value.std_ddof1, digits)}` : "（单次）"}`;
  };
  const psnr = (architecture: string) =>
    decodeReport(rows.find((r) => r.architecture === architecture)?.psnr).mean;
  const full = psnr("full"),
    baseline = psnr("b0"),
    withoutS = psnr("without_s");
  const fullDelta =
    typeof full === "number" && typeof baseline === "number"
      ? full - baseline
      : null;
  const spatialDelta =
    typeof full === "number" && typeof withoutS === "number"
      ? withoutS - full
      : null;
  return (
    <section className="report-section">
      <h3>完整测试与三种子汇总</h3>
      <p className="protocol-note">
        21 次独立训练均完成 80 轮；21 份神经权重与 DCP 各测试 500
        幅图。神经方法报告 3 个种子的均值 ± 样本标准差，DCP 只评价一次。
      </p>
      <div
        className="table-scroll"
        role="region"
        tabIndex={0}
        aria-label="三种子质量汇总"
      >
        <table className="data-table">
          <thead>
            <tr>
              <th>方法</th>
              <th>PSNR ↑（dB）</th>
              <th>SSIM ↑</th>
              <th>参数量</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={String(r.architecture)}>
                <td>
                  {modelNames[String(r.architecture)] ?? String(r.architecture)}
                </td>
                <td className="numeric">{quality(r.psnr, 3)}</td>
                <td className="numeric">{quality(r.ssim, 4)}</td>
                <td className="numeric">{String(r.parameters)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="protocol-note">
        Full 相比 B0 的平均 PSNR 差值为 {format(fullDelta)} dB；without S 相比
        Full 的差值为 {format(spatialDelta)}
        dB。正值表示前者较高，负值表示前者较低。模块的效果须结合各个种子分析。种子标准差不是置信区间；500
        幅图对应 50 个清晰原图组。
      </p>
      <h3>固定输入的推理成本</h3>
      <p className="protocol-note">
        单张 512 × 512，float32，关闭 AMP 和 TF32，预热 20 次、同步计时 100
        次。仅计缓存模型前向，排除读图和写文件。神经网络在 RTX 3090 Ti
        上运行，DCP 在 CPU 上运行，不能作跨设备加速倍数比较。
      </p>
      <div
        className="table-scroll"
        role="region"
        tabIndex={0}
        aria-label="正式推理成本"
      >
        <table className="data-table">
          <thead>
            <tr>
              <th>方法</th>
              <th>设备</th>
              <th>中位数（ms）</th>
              <th>P95（ms）</th>
              <th>卷积 GMAC</th>
              <th>CUDA 分配峰值（MiB）</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={String(r.architecture)}>
                <td>
                  {modelNames[String(r.architecture)] ?? String(r.architecture)}
                </td>
                <td>{r.device === "cpu" ? "CPU" : "GPU"}</td>
                <td className="numeric">{format(r.median_ms)}</td>
                <td className="numeric">{format(r.p95_ms)}</td>
                <td className="numeric">
                  {typeof r.macs === "number" ? format(r.macs / 1e9) : "不适用"}
                </td>
                <td className="numeric">{format(r.peak_allocated_mib, 2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="protocol-note">
        卷积运算量不含插值、激活、池化和恢复式；CUDA
        分配峰值不是整卡显存占用。测试采用按通道二维 RGB
        SSIM，不能与其他定义的文献数字直接排名。
      </p>
    </section>
  );
}
