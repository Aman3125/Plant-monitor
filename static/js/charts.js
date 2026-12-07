// Draws one history chart per sensor on the dashboard with Chart.js.
// Each sensor has its own unit, so each gets its own chart instead of sharing one axis.

// Colours for light and dark mode. The line is leaf green to match the site; readings
// outside the healthy range are drawn as bigger red dots, and the healthy range is two dashed grey lines.
const COLOURS = {
  light: { line: '#1e7a46', limit: '#8a8a8a' },
  dark: { line: '#6ecf91', limit: '#9c9c9c' },
};

const charts = [];

// Read a Bootstrap colour, so the charts match the light or dark theme
function cssColour(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function formatTime(ms) {
  return new Date(ms).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

// Put the time labels on round times (e.g. every 30 minutes or every hour), at most 6 of them
const STEPS = [10, 15, 30, 60, 120, 180, 360, 720, 1440].map((minutes) => minutes * 60 * 1000);

function roundTimeTicks(scale) {
  const span = scale.max - scale.min;
  const step = STEPS.find((s) => span / s <= 6) || STEPS[STEPS.length - 1];
  // Line the labels up with local time, not UTC
  const offset = -new Date(scale.min).getTimezoneOffset() * 60 * 1000;
  const ticks = [];
  for (let t = Math.ceil((scale.min + offset) / step) * step - offset; t <= scale.max; t += step) {
    ticks.push({ value: t });
  }
  scale.ticks = ticks;
}

function formatDateTime(ms) {
  return new Date(ms).toLocaleString([], {
    day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit',
  });
}

// Draws a thin vertical line where the mouse is, so it is easy to read across
const crosshair = {
  id: 'crosshair',
  afterDatasetsDraw(chart) {
    const active = chart.tooltip?.getActiveElements();
    if (!active || !active.length) return;
    const x = active[0].element.x;
    const { top, bottom } = chart.chartArea;
    const ctx = chart.ctx;
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(x, top);
    ctx.lineTo(x, bottom);
    ctx.lineWidth = 1;
    ctx.strokeStyle = cssColour('--bs-secondary-color');
    ctx.stroke();
    ctx.restore();
  },
};

function makeChart(canvas, sensor, data) {
  const dark = document.documentElement.getAttribute('data-bs-theme') === 'dark';
  const colours = dark ? COLOURS.dark : COLOURS.light;
  const danger = cssColour('--bs-danger');
  const textColour = cssColour('--bs-secondary-color');
  const gridColour = cssColour('--bs-border-color-translucent');

  const points = data.points.map(([x, y]) => ({ x, y }));
  const outOfRange = (y) => y < data.low || y > data.high;
  const firstX = points[0].x;
  const lastX = points[points.length - 1].x;
  // A flat dashed line across the whole chart at one value
  const limitLine = (value) => ({
    data: [{ x: firstX, y: value }, { x: lastX, y: value }],
    borderColor: colours.limit,
    borderWidth: 1,
    borderDash: [4, 4],
    pointRadius: 0,
    pointHoverRadius: 0,
    isLimit: true,
  });

  return new Chart(canvas, {
    type: 'line',
    data: {
      datasets: [
        {
          label: sensor,
          data: points,
          borderColor: colours.line,
          borderWidth: 2,
          tension: 0.25,
          // Only readings outside the healthy range get a dot
          pointRadius: points.map((p) => (outOfRange(p.y) ? 4 : 0)),
          pointBackgroundColor: points.map((p) => (outOfRange(p.y) ? danger : colours.line)),
          pointBorderColor: cssColour('--bs-tertiary-bg'),
          pointBorderWidth: 2,
          pointHoverRadius: 5,
          pointHitRadius: 8,
          // Let dots at the very edge of the chart show in full
          clip: 8,
        },
        limitLine(data.low),
        limitLine(data.high),
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      // Room for the dots at the right and top edges
      layout: { padding: { right: 8, top: 4 } },
      interaction: { mode: 'nearest', axis: 'x', intersect: false },
      scales: {
        x: {
          type: 'linear',
          min: firstX,
          max: lastX,
          afterBuildTicks: roundTimeTicks,
          ticks: { color: textColour, callback: (value) => formatTime(value) },
          grid: { display: false },
          border: { color: gridColour },
        },
        y: {
          ticks: { color: textColour, maxTicksLimit: 5 },
          grid: { color: gridColour },
          border: { display: false },
        },
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          // Only show the reading, not the dashed limit lines
          filter: (item) => !item.dataset.isLimit,
          displayColors: false,
          callbacks: {
            title: (items) => formatDateTime(items[0].parsed.x),
            label: (item) => {
              const value = item.parsed.y;
              let status = 'OK';
              if (value < data.low) status = '▼ Too low';
              if (value > data.high) status = '▲ Too high';
              return `${value.toFixed(1)} ${data.unit}  ·  ${status}`;
            },
          },
        },
      },
    },
    plugins: [crosshair],
  });
}

// Draw (or redraw) every chart. chartData is { sensor: { unit, low, high, points: [[ms, value], ...] } }
export function drawHistoryCharts(chartData) {
  const draw = () => {
    charts.splice(0).forEach((chart) => chart.destroy());
    for (const [sensor, data] of Object.entries(chartData)) {
      const canvas = document.getElementById(`chart-${sensor}`);
      if (canvas && data.points.length) charts.push(makeChart(canvas, sensor, data));
    }
  };
  draw();
  // Redraw with the right colours when the light / dark theme changes
  new MutationObserver(draw).observe(document.documentElement, {
    attributes: true,
    attributeFilter: ['data-bs-theme'],
  });
}
