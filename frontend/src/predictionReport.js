const HORIZONS = [
  { key: 'current', label: 'Present', short: 'Present', days: 0 },
  { key: '7_days', label: '7 days', short: '7 days', days: 7 },
  { key: '15_days', label: '15 days', short: '15 days', days: 15 },
  { key: '30_days', label: '30 days', short: '30 days', days: 30 },
  { key: '60_days', label: '60 days', short: '60 days', days: 60 },
];

const COLORS = {
  ink: [26, 48, 37],
  muted: [91, 109, 97],
  green: [40, 99, 79],
  low: [92, 149, 107],
  moderate: [207, 148, 51],
  high: [191, 81, 72],
  pale: [244, 248, 244],
  white: [255, 255, 255],
  line: [222, 231, 223],
};

const riskColors = {
  low: { main: COLORS.low, pale: [237, 246, 239] },
  moderate: { main: COLORS.moderate, pale: [251, 245, 231] },
  high: { main: COLORS.high, pale: [251, 239, 237] },
};

function getRiskColor(level = '') {
  const normalizedLevel = level.toLowerCase();
  if (normalizedLevel.includes('high')) return riskColors.high;
  if (normalizedLevel.includes('moderate')) return riskColors.moderate;
  return riskColors.low;
}

function formatNumber(value, decimals = 1) {
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(decimals) : '-';
}

function formatDate(value) {
  if (!value) return '-';
  return new Date(`${value}T12:00:00`).toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

function getForecastDate(dataDate, horizon) {
  if (!dataDate || !horizon) return '-';
  const date = new Date(`${dataDate}T12:00:00`);
  date.setDate(date.getDate() + horizon.days);
  return date.toLocaleDateString(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
  });
}

function drawMetricCard(pdf, { x, y, width, label, value, unit, color }) {
  pdf.setFillColor(...COLORS.white);
  pdf.setDrawColor(...COLORS.line);
  pdf.roundedRect(x, y, width, 33, 2, 2, 'FD');
  pdf.setFillColor(...color);
  pdf.roundedRect(x + 4, y + 5, 2, 22, 1, 1, 'F');
  pdf.setFont('helvetica', 'bold');
  pdf.setFontSize(8);
  pdf.setTextColor(...COLORS.muted);
  pdf.text(label.toUpperCase(), x + 10, y + 12);
  pdf.setFontSize(17);
  pdf.setTextColor(...color);
  pdf.text(`${value}${unit}`, x + 10, y + 25);
}

function drawProbabilityRows(pdf, data, activeHorizon) {
  const barX = 53;
  const barWidth = 130;
  const barHeight = 3.8;
  const rowsStartY = 157;
  const colors = {
    low: COLORS.low,
    moderate: COLORS.moderate,
    high: COLORS.high,
  };

  HORIZONS.forEach((horizon, index) => {
    const y = rowsStartY + index * 8.5;
    const prediction = data.predictions?.[horizon.key];
    const probabilities = prediction?.probabilities || {};

    pdf.setFillColor(
      ...(horizon.key === activeHorizon ? [237, 245, 239] : [249, 251, 249]),
    );
    pdf.roundedRect(15, y, 267, 7, 1, 1, 'F');

    pdf.setFont('helvetica', horizon.key === activeHorizon ? 'bold' : 'normal');
    pdf.setFontSize(7.5);
    pdf.setTextColor(...COLORS.ink);
    pdf.text(horizon.short, 18, y + 4.8);

    let segmentX = barX;
    ['low', 'moderate', 'high'].forEach((risk) => {
      const percent = Math.max(0, Math.min(100, Number(probabilities[risk]) || 0));
      const segmentWidth = (barWidth * percent) / 100;
      if (segmentWidth > 0) {
        pdf.setFillColor(...colors[risk]);
        pdf.rect(segmentX, y + (7 - barHeight) / 2, segmentWidth, barHeight, 'F');
        segmentX += segmentWidth;
      }
    });

    pdf.setFont('helvetica', 'normal');
    pdf.setFontSize(7);
    pdf.setTextColor(...COLORS.muted);
    pdf.text(
      `Low ${formatNumber(probabilities.low, 0)}%   Moderate ${formatNumber(probabilities.moderate, 0)}%   High ${formatNumber(probabilities.high, 0)}%`,
      190,
      y + 4.8,
    );
  });
}

export async function downloadPredictionReport(data, activeHorizon) {
  const active = HORIZONS.find((horizon) => horizon.key === activeHorizon) || HORIZONS[0];
  const prediction = data.predictions?.[active.key];
  if (!prediction) {
    throw new Error('The selected forecast is not available for the report.');
  }

  const { jsPDF } = await import('jspdf');
  const pdf = new jsPDF({ orientation: 'landscape', unit: 'mm', format: 'a4' });
  const pageWidth = pdf.internal.pageSize.getWidth();
  const region = (data.location || 'Selected region').replace(/_/g, ' ');
  const riskColor = getRiskColor(prediction.level);
  const factors = prediction.factors || {};

  pdf.setFillColor(24, 64, 48);
  pdf.rect(0, 0, pageWidth, 40, 'F');
  pdf.setFont('helvetica', 'bold');
  pdf.setFontSize(11);
  pdf.setTextColor(193, 225, 203);
  pdf.text('DROUGHTLENS  /  CLIMATE INTELLIGENCE', 15, 11);
  pdf.setFontSize(22);
  pdf.setTextColor(...COLORS.white);
  pdf.text('Drought Risk Report', 15, 23);
  pdf.setFont('helvetica', 'normal');
  pdf.setFontSize(11);
  pdf.text(region, 15, 32);
  pdf.setFontSize(8);
  pdf.setTextColor(220, 237, 224);
  pdf.text('VISUAL FORECAST SUMMARY', pageWidth - 15, 12, { align: 'right' });
  pdf.text(`Generated ${new Date().toLocaleDateString()}`, pageWidth - 15, 20, {
    align: 'right',
  });

  pdf.setFont('helvetica', 'bold');
  pdf.setFontSize(8);
  pdf.setTextColor(...COLORS.green);
  pdf.text('SELECTED FORECAST', 15, 47);

  pdf.setFillColor(...riskColor.pale);
  pdf.setDrawColor(...riskColor.main);
  pdf.roundedRect(15, 51, 91, 42, 3, 3, 'FD');
  pdf.setFontSize(8);
  pdf.setTextColor(...COLORS.muted);
  pdf.text(`${active.label.toUpperCase()} OUTLOOK`, 21, 59);
  pdf.setFontSize(20);
  pdf.setTextColor(...riskColor.main);
  pdf.text(prediction.level || 'Risk unavailable', 21, 71);
  pdf.setFont('helvetica', 'normal');
  pdf.setFontSize(8);
  pdf.setTextColor(...COLORS.ink);
  pdf.text(pdf.splitTextToSize(prediction.description || '', 79), 21, 79);

  pdf.setFillColor(...COLORS.pale);
  pdf.setDrawColor(...COLORS.line);
  pdf.roundedRect(112, 51, 170, 42, 3, 3, 'FD');
  pdf.setFont('helvetica', 'bold');
  pdf.setFontSize(8);
  pdf.setTextColor(...COLORS.green);
  pdf.text('FORECAST DETAILS', 119, 59);

  const details = [
    { label: 'FORECAST DATE', value: getForecastDate(data.data_date, active) },
    { label: 'OBSERVATIONS THROUGH', value: formatDate(data.data_date) },
    { label: 'STUDY COORDINATES', value: `${data.latitude} N, ${data.longitude} E` },
  ];
  details.forEach((detail, index) => {
    const x = 119 + index * 53;
    if (index > 0) {
      pdf.setDrawColor(...COLORS.line);
      pdf.line(x - 5, 64, x - 5, 86);
    }
    pdf.setFont('helvetica', 'bold');
    pdf.setFontSize(6.5);
    pdf.setTextColor(...COLORS.muted);
    pdf.text(detail.label, x, 70);
    pdf.setFontSize(9);
    pdf.setTextColor(...COLORS.ink);
    pdf.text(pdf.splitTextToSize(String(detail.value), 47), x, 78);
  });

  pdf.setFont('helvetica', 'bold');
  pdf.setFontSize(8);
  pdf.setTextColor(...COLORS.green);
  pdf.text(`WEATHER FACTORS  /  ${active.label.toUpperCase()} VALUES`, 15, 103);

  const metricGap = 6;
  const metricWidth = (267 - metricGap * 2) / 3;
  const metricY = 107;
  drawMetricCard(pdf, {
    x: 15,
    y: metricY,
    width: metricWidth,
    label: 'Daily rainfall',
    value: formatNumber(factors.rainfall_mm, 2),
    unit: ' mm',
    color: [72, 119, 149],
  });
  drawMetricCard(pdf, {
    x: 15 + metricWidth + metricGap,
    y: metricY,
    width: metricWidth,
    label: 'Mean temperature',
    value: formatNumber(factors.temperature_c, 2),
    unit: ' °C',
    color: [163, 91, 34],
  });
  drawMetricCard(pdf, {
    x: 15 + (metricWidth + metricGap) * 2,
    y: metricY,
    width: metricWidth,
    label: 'Soil moisture',
    value: formatNumber(factors.soil_moisture_percent, 1),
    unit: '%',
    color: [40, 118, 104],
  });

  pdf.setFont('helvetica', 'bold');
  pdf.setFontSize(8);
  pdf.setTextColor(...COLORS.green);
  pdf.text('RISK PROBABILITY BY FORECAST PERIOD', 15, 151);

  const legend = [
    { label: 'Low', color: COLORS.low },
    { label: 'Moderate', color: COLORS.moderate },
    { label: 'High', color: COLORS.high },
  ];
  legend.forEach((item, index) => {
    const x = 211 + index * 25;
    pdf.setFillColor(...item.color);
    pdf.circle(x, 148.5, 1.5, 'F');
    pdf.setFont('helvetica', 'normal');
    pdf.setFontSize(7);
    pdf.setTextColor(...COLORS.muted);
    pdf.text(item.label, x + 3, 149.5);
  });

  drawProbabilityRows(pdf, data, active.key);

  pdf.setDrawColor(...COLORS.line);
  pdf.line(15, 203, pageWidth - 15, 203);
  pdf.setFont('helvetica', 'normal');
  pdf.setFontSize(7);
  pdf.setTextColor(...COLORS.muted);
  pdf.text(
    'Model estimates are for decision support and are not official drought declarations.',
    15,
    208,
  );
  pdf.text('DroughtLens', pageWidth - 15, 208, { align: 'right' });

  const filename = `${region.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-drought-risk-report-${data.data_date || 'latest'}.pdf`;
  pdf.save(filename);
}
