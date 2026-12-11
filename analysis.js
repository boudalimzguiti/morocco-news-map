(() => {
  'use strict';

  const $ = id => document.getElementById(id);
  const t = (key, values) => window.MoroccoI18n.t(key, values);
  const locale = () => window.MoroccoI18n.locale;
  const escapeHtml = value => String(value ?? '').replace(/[&<>"']/g, char => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[char]);
  const views = ['map-view', 'analysis-view'];

  document.querySelectorAll('.nav-tab').forEach(button => button.addEventListener('click', () => {
    const target = button.dataset.view;
    views.forEach(id => {
      const element = $(id);
      if (element) {
        element.style.display = id === target ? (id === 'map-view' ? 'flex' : 'block') : 'none';
        element.classList.toggle('active', id === target);
      }
    });
    document.querySelectorAll('.nav-tab').forEach(tab => tab.classList.toggle('active', tab === button));
    if (target === 'map-view') window.dispatchEvent(new Event('resize'));
  }));

  const normalize = value => String(value || '').toLocaleLowerCase('ar')
    .normalize('NFD')
    .replace(/[\u0300-\u036f\u064b-\u065f\u0670\u0640]/g, '')
    .replace(/[أإآ]/g, 'ا')
    .replace(/ة/g, 'ه')
    .replace(/ى/g, 'ي')
    .replace(/[^a-z0-9\u0600-\u06ff]+/g, ' ')
    .trim();

  const regions = [
    { id: 'tangier', aliases: ['tanger', 'tangier', 'tetouan', 'chefchaouen', 'chaouen', 'al hoceima', 'fnideq', 'martil', 'larache', 'ouazzane', 'طنجه', 'طنجة', 'تطوان', 'شفشاون', 'الحسيمه', 'الحسيمة', 'العرائش'] },
    { id: 'oriental', aliases: ['oujda', 'nador', 'berkane', 'taourirt', 'jerada', 'figuig', 'driouch', 'وجده', 'وجدة', 'الناظور', 'بركان', 'تاوريرت', 'جرادة'] },
    { id: 'fes', aliases: ['fes', 'meknes', 'taza', 'taounate', 'sefrou', 'ifrane', 'el hajeb', 'boulemane', 'فاس', 'مكناس', 'تازة', 'تاونات', 'صفرو', 'إفران', 'ايفران'] },
    { id: 'rabat', aliases: ['rabat', 'sale', 'kenitra', 'temara', 'skhirat', 'khemisset', 'sidi slimane', 'sidi kacem', 'الرباط', 'سلا', 'القنيطرة', 'تمارة', 'الخميسات'] },
    { id: 'casablanca', aliases: ['casablanca', 'mohammedia', 'settat', 'berrechid', 'el jadida', 'azemmour', 'benslimane', 'dar bouazza', 'el mansouria', 'الدار البيضاء', 'المحمدية', 'سطات', 'برشيد', 'الجديدة'] },
    { id: 'marrakech', aliases: ['marrakech', 'marrakesh', 'safi', 'essaouira', 'chichaoua', 'youssoufia', 'el kelaa', 'مراكش', 'آسفي', 'اسفي', 'الصويرة', 'شيشاوة'] },
    { id: 'benimellal', aliases: ['beni mellal', 'khouribga', 'khenifra', 'azilal', 'fquih ben salah', 'قصبة تادلة', 'بني ملال', 'خريبكة', 'خنيفرة', 'أزيلال'] },
    { id: 'draa', aliases: ['errachidia', 'ouarzazate', 'zagora', 'tinghir', 'midelt', 'rissani', 'الرشيدية', 'ورزازات', 'زاكورة', 'تنغير', 'ميدلت'] },
    { id: 'souss', aliases: ['agadir', 'taroudant', 'tiznit', 'inezgane', 'ait melloul', 'biougra', 'أكادير', 'تارودانت', 'تزنيت', 'إنزكان', 'ايت ملول'] },
    { id: 'guelmim', aliases: ['guelmim', 'tan tan', 'sidi ifni', 'assa', 'zag', 'كلميم', 'طانطان', 'سيدي إفني', 'سيدي افني'] },
    { id: 'laayoune', aliases: ['laayoune', 'boujdour', 'tarfaya', 'smara', 'العيون', 'بوجدور', 'طرفاية', 'السمارة'] },
    { id: 'dakhla', aliases: ['dakhla', 'aousserd', 'الداخلة', 'اوسرد'] }
  ].map(region => ({ ...region, aliases: region.aliases.map(normalize) }));
  const regionFor = place => {
    const normalized = ` ${normalize(place)} `;
    return regions.find(region => region.aliases.some(alias => normalized.includes(` ${alias} `)))?.id || null;
  };
  const regionLabel = id => id ? t(`region.${id}`) : t('region.unclassified');
  const categoryLabel = category => {
    const key = `category.${String(category || '').toLowerCase()}`;
    const translated = t(key);
    return translated === key ? String(category || t('category.uncategorised')) : translated;
  };
  const monthLabel = month => {
    const date = new Date(`${month}-01T00:00:00Z`);
    return Number.isNaN(date.getTime()) ? month : new Intl.DateTimeFormat(locale(), {
      month: 'short', year: '2-digit', timeZone: 'UTC'
    }).format(date);
  };
  const distinct = articles => [...new Map(
    articles.filter(article => article?.id).map(article => [String(article.id), article])
  ).values()];
  const renderBars = (id, items) => {
    const element = $(id);
    if (!element) return;
    const max = Math.max(1, ...items.map(item => item[1]));
    element.innerHTML = items.length ? items.map(([label, value]) =>
      `<div class="bar-row"><span class="bar-label" title="${escapeHtml(label)}">${escapeHtml(label)}</span><span class="bar-track"><span class="bar-fill" style="display:block;width:${Math.max(2, value / max * 100)}%"></span></span><span class="bar-value">${value}</span></div>`
    ).join('') : `<div class="archive-empty">${escapeHtml(t('analysis.noData'))}</div>`;
  };

  let allArticles = [];
  const renderAnalysis = () => {
    const range = $('analysis-range')?.value || 'all';
    const cutoff = range === 'all' ? null : Date.now() - Number(range) * 86400000;
    const rows = allArticles.filter(article => {
      const time = Date.parse(`${article.date || ''}T00:00:00Z`);
      return !cutoff || (!Number.isNaN(time) && time >= cutoff);
    });
    const categories = new Map();
    const cities = new Map();
    const sources = new Map();
    const regionCounts = new Map(regions.map(region => [region.id, 0]));
    regionCounts.set('unclassified', 0);
    const months = new Map();
    for (const article of rows) {
      const category = article.category || t('category.uncategorised');
      const city = article.city || t('location.unspecified');
      const source = article.source_name || t('source.unknown');
      const region = regionFor(city) || 'unclassified';
      const month = String(article.date || '').slice(0, 7);
      categories.set(category, (categories.get(category) || 0) + 1);
      cities.set(city, (cities.get(city) || 0) + 1);
      sources.set(source, (sources.get(source) || 0) + 1);
      regionCounts.set(region, (regionCounts.get(region) || 0) + 1);
      if (/^\d{4}-\d{2}$/.test(month)) months.set(month, (months.get(month) || 0) + 1);
    }

    const top = values => [...values.entries()].sort((first, second) =>
      second[1] - first[1] || first[0].localeCompare(second[0]));
    const categoryTop = top(categories);
    const sourceTop = top(sources);
    const cityTop = top(cities);
    const monthTop = top(months);
    const classifiedRegions = regions.map(region => [regionLabel(region.id), regionCounts.get(region.id)]);
    const regionalCoverage = [
      ...classifiedRegions,
      [regionLabel('unclassified'), regionCounts.get('unclassified')]
    ];
    const total = rows.length || 1;
    const topFiveCount = sourceTop.slice(0, 5).reduce((sum, item) => sum + item[1], 0);
    const topFiveShare = (topFiveCount / total * 100).toFixed(1);
    const metric = (value, label) => `<div class="metric"><strong>${escapeHtml(value)}</strong><span>${escapeHtml(label)}</span></div>`;
    $('analysis-metrics').innerHTML =
      metric(rows.length, t('metric.stories')) +
      metric(cities.size, t('metric.locations')) +
      metric(sources.size, t('metric.sources')) +
      metric(categories.size, t('metric.categories')) +
      metric(`${topFiveShare}%`, t('metric.topShare'));

    renderBars('monthly-chart', monthTop.slice(-12).sort((a, b) => a[0].localeCompare(b[0]))
      .map(([month, count]) => [monthLabel(month), count]));
    renderBars('category-chart', categoryTop.map(([category, count]) => [categoryLabel(category), count]));
    renderBars('city-chart', cityTop.slice(0, 8));
    renderBars('source-chart', sourceTop.slice(0, 8));
    renderBars('region-chart', regionalCoverage.filter(item => item[1] > 0));
    renderBars('region-coverage-chart', regionalCoverage);

    const leadingCategory = categoryTop[0];
    const leadingSource = sourceTop[0];
    const leadingRegion = [...regionCounts.entries()].filter(([id]) => id !== 'unclassified')
      .sort((a, b) => b[1] - a[1])[0];
    const leadingMonth = [...months.entries()].sort((a, b) => b[1] - a[1])[0];
    const insights = [
      [t('insight.category'), leadingCategory
        ? t('insight.categoryText', { name: leadingCategory[0], count: leadingCategory[1], share: `${(leadingCategory[1] / total * 100).toFixed(1)}%` })
        : t('insight.categoryEmpty')],
      [t('insight.source'), leadingSource
        ? t('insight.sourceText', { name: leadingSource[0], count: leadingSource[1], share: `${topFiveShare}%` })
        : t('insight.sourceEmpty')],
      [t('insight.geography'), leadingRegion?.[1]
        ? t('insight.regionText', { name: regionLabel(leadingRegion[0]), count: leadingRegion[1] })
        : t('insight.regionEmpty')],
      [t('insight.time'), leadingMonth
        ? t('insight.timeText', { month: monthLabel(leadingMonth[0]), count: leadingMonth[1] })
        : t('insight.timeEmpty')],
      [t('insight.breadth'), t('insight.breadthText', { places: cities.size, sources: sources.size })],
      [t('insight.limit'), t('insight.limitText')]
    ];
    $('analysis-insights').innerHTML = insights.map(([heading, text]) =>
      `<article class="insight"><strong>${escapeHtml(heading)}</strong><p>${escapeHtml(text)}</p></article>`
    ).join('');
    $('analysis-status').textContent = t('analysis.recordsLoaded', {
      count: allArticles.length, shown: rows.length
    });
  };

  $('analysis-range')?.addEventListener('change', renderAnalysis);
  window.addEventListener('localechange', renderAnalysis);

  const load = async () => {
    try {
      const liveResponse = await fetch(`news.json?v=${Date.now()}`, { cache: 'no-store' });
      if (!liveResponse.ok) throw new Error(t('analysis.liveError'));
      const live = await liveResponse.json();
      let archived = [];
      let archiveWarning = '';
      try {
        const indexResponse = await fetch(`archive/index.json?v=${Date.now()}`, { cache: 'no-store' });
        if (!indexResponse.ok) throw new Error('Archive index unavailable');
        const index = await indexResponse.json();
        const files = Array.isArray(index.months) ? index.months : [];
        const resultSets = await Promise.all(files.map(async month => {
          const response = await fetch(`${String(month.path)}?v=${Date.now()}`, { cache: 'no-store' });
          if (!response.ok) throw new Error(`Could not load ${month.path}`);
          const data = await response.json();
          return Array.isArray(data.articles) ? data.articles : [];
        }));
        archived = resultSets.flat();
      } catch (error) {
        archiveWarning = t('analysis.archiveWarning', { error: error.message });
      }
      allArticles = distinct([...archived, ...(Array.isArray(live.articles) ? live.articles : [])]);
      $('analysis-status').classList.toggle('warning', Boolean(archiveWarning));
      $('analysis-status').textContent = archiveWarning ||
        t('analysis.archiveLoaded', { count: allArticles.length });
      renderAnalysis();
    } catch (error) {
      $('analysis-status').textContent = error.message;
      $('analysis-status').classList.add('warning');
    }
  };
  load();
})();
