/* Folio 示例模式（演示数据 + 内存后端）
 * 只有连不上本地 Folio 服务时才会加载并启用；页面会明确标注「示例模式 · 示例数据」。
 * 示例数据是教学样例，不代表任何真实用户反馈或真实论文原文；真实模式请启动本地程序。
 */
'use strict';

const DEMO_TEMPLATES = [
  { id: 'general', label: '通用' },
  { id: 'humanities', label: '人文社科' },
  { id: 'stem', label: '理工科' },
];
const DEMO_STAGES = ['download', 'convert', 'translate', 'summarize', 'archive'];

const DEMO_PAPERS = [
  {
    slug: 'demo-crossmedia', title: '数智时代高校跨媒介美术教学的能力框架与实施机制', author: '朱琰; 黄秋野',
    category: '普通期刊', source: '美术教育研究', date: '2025', database: '学术期刊', template: 'humanities', conf: '高',
    meta: {
      one_sentence: '构建“能力目标—学习任务—表现证据”框架，把跨媒介美术教学落到可评价的任务上。',
      research_question: '数智时代高校跨媒介美术教学需要什么能力框架，又如何实施？',
      theoretical_framework: '能力本位教育与跨媒介素养理论的结合（示例归纳）。',
      materials: '政策文本与高校跨媒介美术课程案例（教学样例）。',
      method: '政策文本分析 + 高校案例访谈 + 框架建构。',
      debates: ['跨媒介教学应重媒介技术训练还是重意义转译，现有讨论尚未一致。'],
      findings: ['能力框架分为媒介理解、跨域转译、数字协作、审美判断四层', '实施机制强调任务链、作品档案与过程性评价'],
      contributions: ['把能力目标转成可观察的表现证据'],
      limitations: '案例集中在美术类课程，向其他学科迁移仍需检验。',
      keywords: ['跨媒介', '美术教学', '能力框架'],
    },
    pages: [
      '数智时代高校跨媒介美术教学的能力框架与实施机制\n摘要：跨媒介不是媒介的叠加，而是意义在不同媒介之间的转译。本文构建数智时代高校跨媒介美术教学的能力框架与实施机制。\n关键词：跨媒介；美术教学；能力框架',
      '一、问题提出\n数智技术进入课堂后，跨媒介美术教学常被理解为多种工具叠加，能力目标因此难以落到可评价的任务上。',
      '二、能力框架\n本文提出四层能力：媒介理解、跨域转译、数字协作、审美判断。四层能力对应不同的学习任务与表现证据。',
      '三、实施机制\n表现证据让能力目标从口号变成可观察的学习结果。课程通过任务链、作品档案与过程性评价组织教学。',
    ],
    quotes: [
      { text: '跨媒介不是媒介的叠加，而是意义在不同媒介之间的转译。', page: 1 },
      { text: '表现证据让能力目标从口号变成可观察的学习结果。', page: 4 },
    ],
  },
  {
    slug: 'demo-aesthetic', title: '高校美育“顺应壁垒”研究', author: '李博; 杨洪泽; 杨宛萤',
    category: '普通期刊', source: '美育学刊', date: '2025', database: '学术期刊', template: 'humanities', conf: '中',
    meta: {
      one_sentence: '“顺应壁垒”揭示高校美育在制度与课程之间的隐性阻力。',
      research_question: '高校美育推进中存在哪些隐性壁垒？',
      theoretical_framework: '制度主义视角下的组织阻力分析（示例归纳）。',
      materials: '高校美育管理者与教师的质性访谈材料（教学样例）。',
      method: '质性访谈 + 制度分析。',
      debates: ['既有研究多把美育推进缓慢归因于观念，本文强调评价与资源分配的制度约束。'],
      findings: ['壁垒来自评价制度、资源分配与教师认知三层', '评价指标与美育目标错位使课程建设难以持续'],
      limitations: '样本以访谈为主，缺少跨校量化验证。',
      keywords: ['美育', '制度壁垒', '质性研究'],
    },
    pages: [
      '高校美育“顺应壁垒”研究\n摘要：美育的阻力往往不在口号，而在评价与资源的分配方式。本文以质性访谈与制度分析揭示高校美育推进中的隐性壁垒。',
      '一、引言\n美育政策不断加码，但高校美育课程建设仍面临“说起来重要、排起来次要”的处境。',
      '二、制度与资源\n访谈显示，评价指标偏重可量化的科研成果，美育课程的工作量难以被计入，教师因此选择顺应既有评价体系。',
      '三、结论\n“顺应壁垒”来自评价制度、资源分配与教师认知三层，仅靠课程培训难以突破。',
    ],
    quotes: [
      { text: '美育的阻力往往不在口号，而在评价与资源的分配方式。', page: 1 },
      { text: '评价指标偏重可量化的科研成果，美育课程的工作量难以被计入。', page: 3 },
      // 教学样例：这条引文故意不在正文中，用来展示「待核对」
      { text: '评价制度改革应当先于课程建设全面铺开。', page: 4 },
    ],
  },
  {
    slug: 'demo-neuro', title: '国内电影计算神经美学的受众计量：现状与革新', author: '何其微',
    category: '普通期刊', source: '电影艺术', date: '2025', database: '学术期刊', template: 'humanities', conf: '中',
    meta: {
      one_sentence: '计算神经美学为电影受众研究提供了可量化的测量路径。',
      research_question: '国内电影受众研究如何引入计算神经美学的方法？',
      theoretical_framework: '计算神经美学与受众计量（示例归纳）。',
      materials: '国内电影受众研究的文献样本（教学样例）。',
      method: '文献计量 + 实验范式梳理。',
      debates: ['量化测量能否替代阐释性受众研究，学界仍有争论。'],
      findings: ['眼动、皮电与脑电是主要测量手段', '研究重心从“看什么”转向“如何被吸引”'],
      limitations: '实验情境与真实观影场景仍有差距。',
      keywords: ['计算神经美学', '电影受众', '眼动实验'],
    },
    pages: [
      '国内电影计算神经美学的受众计量：现状与革新\n摘要：计算神经美学把审美体验拆成可测量的时间序列。本文梳理国内电影受众研究引入眼动、皮电与脑电方法的现状与革新。',
      '一、现状\n计算神经美学把审美体验拆成可测量的时间序列，眼动、皮电与脑电成为主要测量手段。',
      '二、革新\n研究重心从“看什么”转向“如何被吸引”，但实验情境与真实观影场景仍有差距。',
    ],
    quotes: [
      { text: '计算神经美学把审美体验拆成可测量的时间序列。', page: 1 },
      { text: '研究重心从“看什么”转向“如何被吸引”。', page: 3 },
    ],
  },
  {
    slug: 'demo-transformer', title: 'Attention Is All You Need', author: 'Vaswani',
    category: '普通期刊', source: 'NeurIPS', date: '2017', database: '会议', template: 'stem', conf: '低',
    meta: {
      one_sentence: 'Transformer 用纯注意力结构替代循环与卷积，在机器翻译上更快、效果更好。',
      research_question: '如何在不使用 RNN / CNN 的前提下建模序列依赖？',
      method: '提出完全基于自注意力机制的 Transformer，8 卡 P100 训练 3.5 天。',
      experimental_design: 'WMT 2014 英德 / 英法翻译基准，BLEU 与训练成本对比。',
      data_source: 'WMT 2014 平行语料（教学样例）。',
      findings: ['WMT 2014 英德 28.4 BLEU，比此前最好结果高 2 BLEU 以上', '训练成本显著低于同类模型'],
      limitations: '长序列注意力的计算开销随长度平方增长。',
      keywords: ['Transformer', '自注意力', '机器翻译'],
    },
    pages: [
      'Attention Is All You Need\nAbstract: The dominant sequence transduction models are based on complex recurrent or convolutional neural networks. We propose a new simple network architecture, the Transformer, based solely on attention mechanisms.',
      '1 Introduction\nRecurrent models have been the standard for sequence modeling. We propose a new simple network architecture, the Transformer, based solely on attention mechanisms, dispensing with recurrence and convolutions entirely.',
      '4 Results\nOn the WMT 2014 English-to-German translation task, the big transformer model achieves 28.4 BLEU, improving over the previous best results by more than 2 BLEU.',
    ],
    quotes: [
      { text: 'We propose a new simple network architecture, the Transformer, based solely on attention mechanisms.', page: 1 },
      { text: 'On the WMT 2014 English-to-German translation task, the big transformer model achieves 28.4 BLEU.', page: 3 },
    ],
  },
  {
    slug: 'demo-ethics', title: '企业员工工作伦理的结构', author: '王明辉',
    category: '高水平期刊', source: '管理评论', date: '2024', database: '学术期刊', template: 'general', conf: '低',
    meta: {
      one_sentence: '企业员工工作伦理由多个维度构成，可作为招聘与培训的测评依据。',
      research_question: '中国情境下企业员工工作伦理包含哪些结构维度？',
      method: '访谈 + 问卷调查 + 探索性与验证性因素分析。',
      data_and_sample: '多行业企业员工的问卷样本（教学样例）。',
      findings: ['工作伦理呈多维结构', '不同人口学变量在部分维度上差异显著'],
      limitations: '横截面数据难以说明维度之间的因果关系。',
      keywords: ['工作伦理', '结构维度', '问卷'],
    },
    pages: [
      '企业员工工作伦理的结构\n摘要：工作伦理是员工对工作价值与规范的内在认同。本研究通过访谈与问卷调查，探索中国企业员工工作伦理的结构维度。',
      '研究方法\n在访谈基础上编制问卷，先后进行探索性与验证性因素分析，检验工作伦理的多维结构。',
      '结论\n工作伦理呈多维结构，不同人口学变量在部分维度上差异显著。',
    ],
    quotes: [
      { text: '工作伦理是员工对工作价值与规范的内在认同。', page: 1 },
      { text: '不同人口学变量在部分维度上差异显著。', page: 3 },
    ],
  },
  {
    slug: 'demo-pipe', title: '大直径双线顶管施工对既有输水干渠的变形影响研究', author: '高海彬',
    category: '普通期刊', source: '岩土工程学报', date: '2024', database: '学术期刊', template: 'stem', conf: '低',
    meta: {
      one_sentence: '双线顶管先后施工会叠加扰动，需控制顶进参数与既有干渠变形。',
      research_question: '双线顶管下穿既有输水干渠时变形如何演化？',
      method: '数值模拟 + 现场监测对比。',
      data_and_sample: '数值模型与现场沉降监测数据（教学样例）。',
      findings: ['后行顶管引起二次扰动', '控制顶进力与同步注浆可显著降低沉降'],
      limitations: '数值参数依赖工程经验，需更多现场数据标定。',
      keywords: ['双线顶管', '输水干渠', '变形监测'],
    },
    pages: [
      '大直径双线顶管施工对既有输水干渠的变形影响研究\n摘要：双线顶管施工存在明显的空间叠加效应。本文结合数值模拟与现场监测，分析下穿既有输水干渠时的变形演化。',
      '一、方法\n建立三维数值模型并与现场沉降监测对比，分析先后顶进引起的变形叠加。',
      '二、结论\n后行顶管引起二次扰动；控制顶进力与同步注浆可显著降低沉降。',
    ],
    quotes: [
      { text: '双线顶管施工存在明显的空间叠加效应。', page: 1 },
      { text: '后行顶管引起二次扰动。', page: 3 },
    ],
  },
  {
    slug: 'demo-award', title: '德国学者波佩尔荣获中国政府友谊奖', author: '叶枝梅',
    category: '普通期刊', source: '国际人才交流', date: '2024', database: '报纸', template: 'general', conf: '低',
    meta: {
      one_sentence: '报道波佩尔获中国政府友谊奖及其推动中德学术交流的事迹。',
      research_question: '原文未说明',
      method: '人物报道。',
      findings: ['长期推动中德听觉与神经科学研究合作'],
      limitations: '原文未说明',
      keywords: ['中德交流', '人物报道'],
    },
    pages: [
      '德国学者波佩尔荣获中国政府友谊奖\n报道德国学者波佩尔获中国政府友谊奖，以及他长期推动中德听觉与神经科学研究合作的事迹。',
      '合作历程\n科学合作是跨越国界的长期工作。波佩尔团队与中国高校合作开展听觉与神经科学研究多年。',
    ],
    quotes: [{ text: '科学合作是跨越国界的长期工作。', page: 2 }],
  },
];

// 示例知网勾选清单：为内置样例准备完整教学材料（明确标注为教学样例，非真实论文原文）
const DEMO_CNKI = [
  {
    title: '生成式人工智能时代的学术阅读：工具、能力与边界', author: '张敏', category: '普通期刊', date: '2025',
    database: '学术期刊', source: '图书情报工作', template: 'general', conf: '中', lang: 'zh',
    meta: {
      one_sentence: '生成式 AI 能降低学术阅读的理解成本，但工具输出不能直接当作事实，需要与来源核对、引用伦理的边界意识配套。',
      research_question: '生成式人工智能如何改变研究者的学术阅读方式，其能力与边界在哪里？',
      method: '文献综述 + 工具能力分析（示例教学材料）。',
      data_and_sample: '生成式 AI 阅读工具的能力对比与典型使用场景（教学样例）。',
      findings: ['生成式工具可以辅助文献定位、概念解释与结构化摘要', '引用与结论必须回到原文核对，不能把模型输出直接当作事实', '研究者需要具备提示、核验与批判阅读能力'],
      contributions: ['把学术阅读中的工具能力与核验边界放在同一框架下讨论'],
      limitations: '示例教学材料，未包含实证测量。',
      keywords: ['生成式人工智能', '学术阅读', '信息素养'],
    },
    pages: [
      '生成式人工智能时代的学术阅读：工具、能力与边界\n摘要：生成式人工智能正在改变研究者获取与理解文献的方式，但工具输出不能直接当作事实。',
      '一、工具能力\n生成式工具可以辅助文献定位、概念解释与结构化摘要，从而降低初步理解的成本。\n二、能力要求\n研究者需要具备提示、核验与批判阅读能力，把模型输出当作线索而不是结论。',
      '三、边界\n引用与结论必须回到原文核对；模型可能产生看似合理但并不存在的引文。',
    ],
    quotes: [
      { text: '生成式工具可以辅助文献定位、概念解释与结构化摘要，从而降低初步理解的成本。', page: 2 },
      { text: '引用与结论必须回到原文核对；模型可能产生看似合理但并不存在的引文。', page: 3 },
      // 教学样例：这条引文故意不在正文中，用来展示「待核对」
      { text: '生成式阅读工具已经可以完全替代研究者的批判性阅读。', page: 3 },
    ],
  },
  {
    title: '跨媒介叙事中的视觉注意力分配机制', author: '李思远', category: '学位论文', date: '2025',
    database: '学位论文', source: '华东师范大学', template: 'stem', conf: '中', lang: 'zh',
    meta: {
      one_sentence: '跨媒介叙事通过镜头节奏与视觉线索引导注意力分配，眼动指标能刻画这种分配过程。',
      research_question: '跨媒介叙事中，视觉注意力如何在文本、图像与动态画面之间分配？',
      objective: '刻画跨媒介叙事中的视觉注意力分配机制。',
      experimental_design: '眼动实验：记录首次注视时间与注视时长，比较不同叙事条件下的注意力分配。',
      data_source: '实验被试的眼动数据（示例教学样例）。',
      method: '眼动实验 + 统计分析（示例教学材料）。',
      results: ['动态画面中的视觉线索显著缩短首次注视时间', '文本与图像并置时注意力在两者之间来回切换'],
      findings: ['动态画面中的视觉线索显著缩短首次注视时间', '文本与图像并置时注意力在两者之间来回切换'],
      novelty: '把跨媒介叙事的注意力分配放到可测量的眼动指标下考察。',
      limitations: '示例教学材料，样本规模有限。',
      keywords: ['跨媒介叙事', '视觉注意力', '眼动实验'],
    },
    pages: [
      '跨媒介叙事中的视觉注意力分配机制\n摘要：跨媒介叙事通过镜头节奏与视觉线索引导注意力分配，眼动指标可以刻画这一过程。',
      '一、研究设计\n采用眼动实验记录被试的首次注视时间与注视时长，比较不同叙事条件下的注意力分配。',
      '二、结果\n动态画面中的视觉线索显著缩短首次注视时间；文本与图像并置时，注意力在两者之间来回切换。',
    ],
    quotes: [
      { text: '动态画面中的视觉线索显著缩短首次注视时间。', page: 3 },
      { text: '文本与图像并置时，注意力在两者之间来回切换。', page: 3 },
    ],
  },
];

const DEMO_ANALYSIS = {
  slugs: ['demo-crossmedia', 'demo-aesthetic', 'demo-neuro'],
  common: [
    {
      statement: '三篇都把“审美 / 美育如何被观察和评价”作为核心问题，并指向可测量的证据。',
      papers: ['demo-crossmedia', 'demo-aesthetic', 'demo-neuro'],
      evidence: [
        { slug: 'demo-crossmedia', quote: '表现证据让能力目标从口号变成可观察的学习结果。' },
        { slug: 'demo-neuro', quote: '计算神经美学把审美体验拆成可测量的时间序列。' },
      ],
      inference: false,
    },
  ],
  conflicts: [
    {
      statement: '对“评价”的作用判断不同：跨媒介教学把表现证据当作落地的抓手，美育研究则把评价制度视为隐性壁垒的来源。',
      papers: ['demo-crossmedia', 'demo-aesthetic'],
      evidence: [
        { slug: 'demo-crossmedia', quote: '表现证据让能力目标从口号变成可观察的学习结果。' },
        { slug: 'demo-aesthetic', quote: '评价指标偏重可量化的科研成果，美育课程的工作量难以被计入。' },
      ],
      inference: false,
    },
  ],
  gaps: [
    {
      statement: '三篇都没有在同一实证框架里同时检验“跨媒介任务的过程性评价”与“制度性壁垒”，两者的交叉影响可能是潜在研究空白。',
      papers: ['demo-crossmedia', 'demo-aesthetic', 'demo-neuro'],
      evidence: [{ slug: 'demo-aesthetic', quote: '“顺应壁垒”来自评价制度、资源分配与教师认知三层。' }],
      inference: true,
    },
  ],
  note: '这是示例模式内置的教学样例分析（非模型实时生成），用来展示共同观点 / 冲突 / 空白与证据回溯的呈现方式；真实模式由模型依据你库里的摘要生成，并对每条证据回原文核对。',
};

const demo = (() => {
  const STORE_KEY = 'folio_demo_v03';
  const TPL_LABEL = Object.fromEntries(DEMO_TEMPLATES.map((t) => [t.id, t.label]));
  const norm = (s) => String(s || '').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
  const now = () => {
    const d = new Date();
    const p = (n) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  };

  let scenario = 'done';
  let papers = [];
  let userLayer = {};
  let collected = [];
  let logs = [];
  let settings = {
    root: '~/Documents/Trae黑客松/paperflow/演示库',
    topic: '演示主题（示例数据）',
    baseUrl: 'https://api.deepseek.com',
    model: 'deepseek-chat',
    apiKeySaved: false,
    zoteroOn: false,
    zoteroUser: '',
    zoteroKeySaved: false,
    obsidianOn: true,
    vault: '~/Documents/Obsidian/DemoVault',
    obsRoot: '文献库',
    translateOn: false,
    translateBackfill: false,
    summaryTemplate: 'general',
  };
  const job = { id: '', running: false, name: '', lines: [], done: 0, total: 0, label: '', percent: 0, elapsed: 0, cancel_requested: false };
  let runToken = 0;
  let cancelFlag = false;
  let activeRun = null;
  const timers = new Set();
  const sleepers = new Map();

  function log(text) {
    logs.push(String(text));
    if (logs.length > 160) logs.shift();
  }

  function locate(pages, quote) {
    const q = norm(quote);
    if (!q) return { matched: false, page: null };
    for (let i = 0; i < pages.length; i++) {
      if (norm(pages[i]).includes(q)) return { matched: true, page: i + 1 };
    }
    return { matched: false, page: null };
  }

  function hashKey(str) {
    let h1 = 0x811c9dc5;
    let h2 = 0x1000193;
    for (let i = 0; i < str.length; i++) {
      const c = str.charCodeAt(i);
      h1 = Math.imul(h1 ^ c, 16777619) >>> 0;
      h2 = Math.imul(h2 ^ c, 2654435761) >>> 0;
    }
    return (h1.toString(16).padStart(8, '0') + h2.toString(16).padStart(8, '0')).slice(0, 16);
  }

  function evidenceKey(e) {
    return hashKey(`${norm(e.text)}|${e.page == null ? '' : e.page}|${norm(e.sentence).slice(0, 240)}`);
  }

  function makeEvidence(seed) {
    const pages = seed.pages || [];
    return (seed.quotes || []).map((q, idx) => {
      const hit = locate(pages, q.text);
      const e = {
        index: idx, text: q.text, claimed_page: q.page || null, page: hit.page,
        matched: hit.matched, match_kind: hit.matched ? 'exact' : 'none',
        sentence: hit.matched ? q.text : '', status: hit.matched ? 'verified' : 'pending',
      };
      e.key = evidenceKey(e);
      return e;
    });
  }

  // 示例模式只为内置样例（含知网示例两条）准备了完整教学材料；任意文件名导入只登记，不假装能生成摘要
  function hasTeachingMaterial(seed) {
    if (!seed || !seed.meta) return false;
    const one = String(seed.meta.one_sentence || '').trim();
    const findings = Array.isArray(seed.meta.findings) ? seed.meta.findings.filter((x) => String(x || '').trim()) : [seed.meta.findings].filter(Boolean);
    return !!(one && findings.length) && Array.isArray(seed.pages) && seed.pages.length > 0;
  }

  function needsTranslateDemo(p) {
    if (!settings.translateOn) return false;
    if (!p.has_md || p.has_zh) return false;
    if (p.stages.translate && p.stages.translate.ok) return false;
    return settings.translateBackfill || !(p.marks && p.marks.summarize);
  }

  function doTranslateDemo(p) {
    if (p.lang === 'zh') {
      p.stages.translate = { ok: true, at: now(), error: null, skipped: true, reason: '原文已是中文', targets: {} };
      p.marks.translate = true;
      log(`[跳过] ${p.title}：中文原文，无需翻译（示例演示）`);
      return;
    }
    p.has_zh = true;
    p.stages.translate = { ok: true, at: now(), error: null, chunks: 2, targets: {}, skipped: false };
    p.marks.translate = true;
    log(`[翻译] ${p.title}：完成（示例演示，不调用模型）`);
  }

  function buildPaper(seed, i, withSummary = true) {
    const pages = seed.pages || [];
    const evidence = makeEvidence(seed);
    const p = {
      lang: seed.lang || (seed.slug === 'demo-transformer' ? 'en' : 'zh'),
      slug: seed.slug, title: seed.title, author: seed.author, category: seed.category,
      source: seed.source, date: seed.date, database: seed.database, url: '', doi: '', source_id: '', sha256: '',
      pdf_path: `pdf/${seed.category}/${seed.title}_${String(seed.author).split(/[;；]/)[0].trim()}.pdf`,
      note_path: withSummary ? `${settings.obsRoot}/${settings.topic}/${seed.category}/${seed.title}_${String(seed.author).split(/[;；]/)[0].trim()}.md` : '',
      marks: { download: true, convert: !!withSummary, translate: null, summarize: !!withSummary, archive: !!withSummary },
      stages: {
        download: { ok: true, at: '', error: null, targets: {}, skipped: false },
        convert: withSummary ? { ok: true, at: '', error: null, pages: pages.length, warnings: [], targets: {}, skipped: false } : { ok: null, at: null, error: null, targets: {}, skipped: false },
        translate: { ok: null, at: null, error: null, targets: {}, skipped: false },
        summarize: withSummary ? {
          ok: true, at: '', error: null, template: seed.template, confidence: seed.conf,
          evidence: { verified: evidence.filter((e) => e.matched).length, pending: evidence.filter((e) => !e.matched).length },
          targets: {}, skipped: false,
        } : { ok: null, at: null, error: null, targets: {}, skipped: false },
        archive: withSummary ? {
          ok: true, at: '', error: null, note: `${settings.obsRoot}/${settings.topic}/${seed.category}/${seed.title}.md`,
          zotero_key: settings.zoteroOn ? `DEMO${String(i + 1).padStart(4, '0')}` : null,
          targets: settings.zoteroOn
            ? { obsidian: { ok: true }, zotero: { ok: true }, pdf: { ok: true } }
            : { obsidian: { ok: true } },
          partial: false, failed_targets: [], mode: 'full', skipped: false,
        } : { ok: null, at: null, error: null, targets: {}, skipped: false },
      },
      confidence: withSummary ? seed.conf : null,
      error: null,
      has_md: !!withSummary, has_zh: false, has_summary: !!withSummary,
      template: seed.template || 'general', note_stale: false, possible_duplicates: [], possible_reasons: [],
      has_user_notes: false, has_summary_edit: false,
      archive_targets: withSummary ? { obsidian: { ok: true } } : {},
      archive_mode: withSummary ? 'full' : null, archive_partial: false, archive_skipped: false,
      evidence: withSummary ? evidence : null,
      _seed: seed, _withSummary: withSummary,
    };
    return p;
  }

  function loadScenario(mode) {
    // 使旧任务的回调全部失效，并清掉残留的计时器 / 进度 / 日志
    runToken += 1;
    cancelFlag = false;
    wakeSleeps();
    for (const t of Array.from(timers)) clearTimeout(t);
    timers.clear();
    activeRun = null;
    job.id = ''; job.running = false; job.name = ''; job.done = 0; job.total = 0; job.label = ''; job.percent = 0; job.elapsed = 0; job.cancel_requested = false;
    scenario = mode;
    papers = [];
    userLayer = {};
    if (mode !== 'empty') {
      DEMO_PAPERS.forEach((seed, i) => {
        const withSummary = mode === 'done' || i < 3;
        papers.push(buildPaper(seed, i, withSummary));
      });
    }
    collected = [];
    logs = [];
    if (mode === 'empty') log('示例模式：清单为空。可以导入示例 PDF，或从「从知网取文献（示例）」体验勾选。');
    else if (mode === 'mid') log('示例模式：3 篇已完成，4 篇只下载了 PDF，等待转 Markdown。');
    else log('示例模式：7 篇示例文献已走完五段（示例数据，非真实论文原文）。');
  }

  function state() {
    return {
      app_mode: 'demo', version: '0.5.0-demo', topic: settings.topic, root: settings.root,
      vault: settings.vault, zotero: settings.zoteroOn, obsidian: settings.obsidianOn, key_ok: false,
      config_path: '(示例模式不写配置文件)', env_path: '(示例模式)',
      translate_enabled: settings.translateOn, translate_backfill: settings.translateBackfill,
      model: settings.model, endpoint: settings.baseUrl, template_default: settings.summaryTemplate,
      templates: DEMO_TEMPLATES, papers, busy: job.running, job_id: job.id, cancel_requested: job.cancel_requested,
      cnki: { databases: ['学术期刊', '学位论文', '会议', '报纸', '图书'], interval: 10, max_pages: 3 },
      categories: ['高水平期刊', '普通期刊', '学位论文', '会议', '报纸', '图书', '其他'],
      data_boundary: {
        library_root: '(示例模式：仅在浏览器内存中)', pdf_dir: '(示例模式不读取真实文件)', md_dir: '(示例模式)', meta_dir: '(示例模式)',
        notes_dir: '(示例模式)', state_path: '(示例模式)', config_path: '(示例模式)', env_path: '(示例模式)',
        obsidian_vault: settings.vault, obsidian_enabled: settings.obsidianOn, zotero_enabled: settings.zoteroOn,
        model_endpoint: settings.baseUrl, model: settings.model,
      },
      duplicates: [],
      _scenario: scenario,
    };
  }

  function jobSnapshot() {
    return { ...job, lines: logs.slice(-200) };
  }

  function userOf(slug) {
    if (!userLayer[slug]) userLayer[slug] = { notes: '', summary_edit: '', evidence: {}, updated_at: '' };
    return userLayer[slug];
  }

  function paperDetail(slug) {
    const p = papers.find((x) => x.slug === slug);
    if (!p) throw new Error('找不到这篇文献');
    const u = userOf(slug);
    const hasSummary = !!(p.has_summary && p._withSummary && hasTeachingMaterial(p._seed));
    const meta = hasSummary ? { ...p._seed.meta, template: p.template, generated_at: `${p._seed.date || '2025'}（示例教学样例）`, confidence: p.conf } : {};
    const evidence = (p.evidence || []).map((e) => {
      const override = u.evidence[e.key] || '';
      const status = (override === 'verified' || override === 'doubt') ? override : e.status;
      const label = override === 'verified' ? '人工确认' : override === 'doubt' ? '存疑' : (e.match_kind === 'exact' ? '原文匹配' : '待核对');
      return { ...e, user_status: override, auto_status: e.status, status, label };
    });
    const metaMd = hasSummary ? renderSummaryMd(p, meta) : '';
    const edited = !!(u.summary_edit || '').trim();
    return {
      slug: p.slug, title: p.title, author: p.author, category: p.category, source: p.source, date: p.date,
      database: p.database, url: '', doi: '', pdf_url: '', has_pdf: false,
      pages: p.has_md ? p._seed.pages.map((text, i) => ({ page: i + 1, text })) : [],
      md_chars: p.has_md ? p._seed.pages.join('').length : 0,
      summary_generated: metaMd, summary_effective: edited ? u.summary_edit : metaMd, summary_edited: edited,
      meta, evidence, user: { notes: u.notes || '', summary_edit: u.summary_edit || '', updated_at: u.updated_at || '' },
      template: p.template, templates: DEMO_TEMPLATES, note_stale: p.note_stale, note_path: p.note_path,
      zotero_key: p.stages.archive.zotero_key || '', archive: p.stages.archive,
      has_zh: !!p.has_zh, has_md: p.has_md, has_summary: hasSummary,
    };
  }

  function renderSummaryMd(p, meta) {
    if (!meta || !String(meta.one_sentence || '').trim()) return '';
    const L = [`# ${p.title}`, '', `> ${meta.one_sentence}`, ''];
    const add = (title, body) => { if (body) L.push(`## ${title}`, '', body, ''); };
    add('研究问题', meta.research_question);
    if (p.template === 'humanities') {
      add('理论框架', meta.theoretical_framework); add('史料与研究对象', meta.materials); add('研究方法', meta.method);
      add('学术争议与对话', (meta.debates || []).map((x) => `- ${x}`).join('\n'));
    } else if (p.template === 'stem') {
      add('实验设计与方法', meta.experimental_design || meta.method); add('数据来源', meta.data_source || meta.data_and_sample);
    } else add('方法与数据', meta.method);
    add('主要结论', (meta.findings || []).map((x) => `- ${x}`).join('\n'));
    if (meta.limitations) add('局限', meta.limitations);
    if (meta.keywords && meta.keywords.length) add('关键词', meta.keywords.join('、'));
    return L.join('\n');
  }

  function setBusy(on, name = '') {
    job.running = on;
    job.name = on ? name : '';
    if (on) {
      job.id = 'demo-' + Math.random().toString(16).slice(2, 8);
      job.done = 0; job.total = 0; job.percent = 0; job.label = ''; job.cancel_requested = false;
    }
  }

  function wakeSleeps() {
    for (const [t, fn] of Array.from(sleepers.entries())) {
      clearTimeout(t);
      timers.delete(t);
      sleepers.delete(t);
      fn();
    }
  }

  function sleep(ms, token) {
    return new Promise((resolve) => {
      if (cancelFlag || token !== runToken) { resolve(false); return; }
      const finish = (ok) => { timers.delete(t); sleepers.delete(t); resolve(ok); };
      const t = setTimeout(() => finish(token === runToken && !cancelFlag), ms);
      timers.add(t);
      sleepers.set(t, () => finish(false));
    });
  }

  async function runJob(name, worker) {
    if (job.running) return { started: false, error: '已有任务在跑，请等它结束或先取消' };
    runToken += 1;
    const token = runToken;
    cancelFlag = false;
    setBusy(true, name);
    log(`开始（示例演示）：${name}`);
    activeRun = (async () => {
      try { await worker(token); } catch (e) { if (token === runToken) log('[错误] ' + (e && e.message ? e.message : e)); }
      finally {
        if (token === runToken) {
          if (cancelFlag) log('任务已取消：已完成的部分保留');
          const wasCancelled = cancelFlag;
          setBusy(false);
          job.cancel_requested = wasCancelled;
          job.label = '';
          activeRun = null;
        }
      }
    })();
    return { started: true, job_id: job.id };
  }

  async function step(token, slug, label) {
    if (cancelFlag || token !== runToken) return false;
    job.label = label;
    job.total += 1; job.percent = job.total ? Math.round((job.done / job.total) * 100) : 0;
    const ok = await sleep(420, token);
    if (!ok || token !== runToken) return false;
    job.done += 1; job.percent = job.total ? Math.round((job.done / job.total) * 100) : 0;
    return true;
  }

  function summaryStageFor(p, tpl) {
    const ev = makeEvidence(p._seed);
    p.template = tpl;
    p.evidence = ev;
    p.has_summary = true;
    p._withSummary = true;
    p.marks.summarize = true;
    p.confidence = p._seed.conf;
    p.stages.summarize = {
      ok: true, at: now(), error: null, template: tpl, confidence: p._seed.conf,
      evidence: { verified: ev.filter((e) => e.status === 'verified').length, pending: ev.filter((e) => e.status !== 'verified').length },
      targets: {}, skipped: false,
    };
    return { verified: ev.filter((e) => e.status === 'verified').length, pending: ev.filter((e) => e.status !== 'verified').length };
  }

  function archiveStageFor(p, opts = {}) {
    const wantNotes = settings.obsidianOn;
    const wantZotero = settings.zoteroOn;
    if (!wantNotes && !wantZotero) {
      p.stages.archive = { ok: false, at: now(), error: '归档目标都已关闭，本次跳过；可在阅读页导出 Markdown', targets: {}, skipped: true };
      p.marks.archive = false;
      return 'off';
    }
    const pdfOnly = !!opts.pdf_only || !p.has_summary;
    if (wantNotes && !p.has_summary && !opts.pdf_only) {
      p.stages.archive = { ok: false, at: now(), error: '还没有有效摘要，先跑摘要再归档', targets: {}, skipped: false };
      p.marks.archive = false;
      return 'fail';
    }
    const targets = {};
    if (wantNotes && !pdfOnly) targets.obsidian = { ok: true, note: p.note_path || `${settings.obsRoot}/${settings.topic}/${p.category}/${p.title}.md`, external_edit: false, conflict: false };
    if (wantZotero) {
      targets.zotero = { ok: true, key: p.stages.archive.zotero_key || 'DEMO' + Math.random().toString(16).slice(2, 8).toUpperCase() };
      targets.pdf = { ok: true };
    }
    p.stages.archive = {
      ok: true, at: now(), error: null, note: targets.obsidian ? targets.obsidian.note : null,
      zotero_key: targets.zotero ? targets.zotero.key : null, targets, partial: false, failed_targets: [],
      mode: targets.obsidian ? 'full' : 'pdf_only', skipped: false,
    };
    p.marks.archive = true;
    p.note_stale = false;
    p.note_path = targets.obsidian ? targets.obsidian.note : p.note_path;
    p.archive_targets = targets;
    p.archive_mode = p.stages.archive.mode;
    return 'ok';
  }

  async function runStage(stage, opts = {}) {
    const slugs = opts.slugs || null;
    const force = !!opts.force;
    const labelMap = { convert: 'PDF 转 Markdown', translate: '英译中', summarize: '生成摘要', archive: '归档', scan: '扫描 PDF' };
    return runJob(labelMap[stage] || stage, async (token) => {
      let queue = papers.filter((p) => !slugs || slugs.includes(p.slug));
      if (stage === 'translate') {
        if (!settings.translateOn && !slugs) { log('[跳过] 翻译未启用（设置里可开启）'); return; }
        if (!slugs) {
          const pending = queue.filter(needsTranslateDemo);
          if (!pending.length) {
            const oldCount = queue.filter((p) => p.has_md && !p.has_zh && !(p.stages.translate && p.stages.translate.ok)).length;
            if (oldCount && !settings.translateBackfill) log(`[跳过] 只译新增：${oldCount} 篇已摘要的旧文献不补译（可在设置勾选「补译旧文献」）`);
            else log('翻译：没有需要翻译的文献');
            return;
          }
          queue = pending;
        }
      }
      for (const p of queue) {
        if (cancelFlag || token !== runToken) break;
        if (!(await step(token, p.slug, p.title))) break;
        if (stage === 'convert') {
          if (!p.stages.download.ok) { log(`[跳过] ${p.title}：还没有 PDF`); continue; }
          if (p.stages.convert.ok && !force) { log(`[跳过] ${p.title}：已转过`); continue; }
          p.stages.convert = { ok: true, at: now(), error: null, pages: p._seed.pages.length, warnings: [], targets: {}, skipped: false };
          p.marks.convert = true; p.has_md = true; p.error = null;
          log(`[转换] ${p.title}：${p._seed.pages.length} 页 → Markdown（示例）`);
        } else if (stage === 'translate') {
          if (!p.has_md) { log(`[失败] ${p.title}：还没有 Markdown`); continue; }
          if (p.has_zh || (p.stages.translate && p.stages.translate.ok)) { log(`[跳过] ${p.title}：已有译文或无需翻译`); continue; }
          doTranslateDemo(p);
        } else if (stage === 'summarize') {
          if (!p.has_md) { log(`[失败] ${p.title}：没有可用的 Markdown`); continue; }
          if (p.has_summary && !force) { log(`[跳过] ${p.title}：已有摘要`); continue; }
          if (!hasTeachingMaterial(p._seed)) {
            p.stages.summarize = { ok: false, at: now(), error: '示例模式没有这篇的教学材料，不能假装生成摘要（内置样例可生成；真实模式会调用模型）', targets: {}, skipped: false };
            p.marks.summarize = false;
            p.has_summary = false;
            log(`[失败] ${p.title}：示例模式没有这篇的教学材料，不能假装生成摘要（真实模式会调用模型）`);
            continue;
          }
          const tpl = opts.template || p.template || settings.summaryTemplate;
          const stat = summaryStageFor(p, tpl);
          if (p.note_path && force) p.note_stale = true;
          log(`[摘要] ${p.title}（${TPL_LABEL[tpl]}模板 · 示例演示）：证据 ${stat.verified} 条原文匹配 / ${stat.pending} 条待核对`);
        } else if (stage === 'archive') {
          const res = archiveStageFor(p, opts);
          if (res === 'off') log(`[跳过] ${p.title}：归档目标都已关闭`);
          else if (res === 'fail') log(`[失败] ${p.title}：还没有有效摘要，先跑摘要再归档`);
          else {
            const targets = p.stages.archive.targets || {};
            log(`[归档] ${p.title}（示例演示）：${targets.obsidian ? 'Obsidian 笔记已写' : ''}${targets.obsidian && targets.zotero ? ' · ' : ''}${targets.zotero ? 'Zotero 条目 + PDF 已入库' : ''}`);
          }
        }
      }
      if (token === runToken) log('示例演示结束：以上结果只存在于浏览器内存，不会写入真实文献库、Zotero 或 Obsidian。');
    });
  }

  async function runAll(opts = {}) {
    return runJob('全流程（示例演示）', async (token) => {
      if (!settings.translateOn) log('翻译：未启用（设置里可开启），摘要直接读原文（示例演示）');
      else if (!settings.translateBackfill) log('翻译策略：只译新增（已摘要的旧文献不补译；可在设置勾选「补译旧文献」）');
      const queue = papers.slice();
      for (const p of queue) {
        if (cancelFlag || token !== runToken) break;
        if (!(await step(token, p.slug, p.title))) break;
        if (!p.stages.convert.ok || opts.force) {
          p.stages.convert = { ok: true, at: now(), error: null, pages: p._seed.pages.length, warnings: [], targets: {}, skipped: false };
          p.marks.convert = true; p.has_md = true;
        }
        if (needsTranslateDemo(p)) doTranslateDemo(p);
        if (!p.has_summary || opts.force) {
          if (!hasTeachingMaterial(p._seed)) {
            p.stages.summarize = { ok: false, at: now(), error: '示例模式没有这篇的教学材料，不能假装生成摘要（内置样例可生成；真实模式会调用模型）', targets: {}, skipped: false };
            p.marks.summarize = false;
            p.has_summary = false;
            log(`[失败] ${p.title}：示例模式没有教学材料，跳过摘要与归档（真实模式会调用模型）`);
            continue;
          }
          const tpl = opts.template || p.template || settings.summaryTemplate;
          summaryStageFor(p, tpl);
        }
        const arch = archiveStageFor(p, opts);
        if (arch === 'ok') log(`[示例演示] ${p.title}：本流程已处理（示例数据）`);
        else if (arch === 'off') log(`[跳过] ${p.title}：摘要完成，归档目标都已关闭`);
        else if (arch === 'fail') log(`[失败] ${p.title}：先跑摘要再归档`);
      }
      if (token === runToken) log('示例演示结束：以上结果只存在于浏览器内存。');
    });
  }

  function cancel() {
    if (!job.running) return { cancelled: false };
    cancelFlag = true;
    job.cancel_requested = true;
    log('收到取消请求，正在停止当前步骤…');
    wakeSleeps();
    return { cancelled: true };
  }

  async function waitIdle() {
    if (activeRun) {
      try { await activeRun; } catch (e) { /* 忽略：取消后的收尾 */ }
    }
  }

  async function importPdf(filename) {
    const name = String(filename || '示例文献.pdf');
    if (!/\.pdf$/i.test(name)) return { error: '只支持 PDF 文件' };
    const stem = name.replace(/\.pdf$/i, '');
    let title = stem;
    let author = '示例作者';
    if (stem.includes('_')) {
      const cut = stem.lastIndexOf('_');
      title = stem.slice(0, cut).trim();
      author = stem.slice(cut + 1).trim() || author;
    }
    title = title.replace(/_/g, ' ').trim() || '未命名示例文献';
    if (papers.some((p) => p.title === title)) return { ok: true, duplicate: true, title };
    // 内置样例（文件名与示例知网 / 教学样例一致）带完整教学材料；任意其他文件名只登记，不假装能生成摘要
    const sample = DEMO_CNKI.find((r) => r.title === title) || DEMO_PAPERS.find((s) => s.title === title);
    let seed;
    if (sample) {
      seed = {
        ...sample,
        slug: 'demo-import-' + (papers.length + 1), title, author: author || sample.author, category: sample.category || '其他',
        template: sample.template || settings.summaryTemplate, conf: sample.conf || '中', lang: sample.lang || 'zh',
        meta: sample.meta, pages: sample.pages, quotes: sample.quotes || [],
      };
    } else {
      seed = {
        slug: 'demo-import-' + (papers.length + 1), title, author, category: '其他', source: '导入（示例）', date: '2025',
        template: settings.summaryTemplate, conf: '低', lang: 'zh',
        meta: null,
        pages: [`${title}\n示例模式：这是按文件名登记的占位正文（示例数据），没有配套教学材料。真实模式会解析真实 PDF 并调用模型生成摘要。`],
        quotes: [],
      };
    }
    const p = buildPaper(seed, papers.length, false);
    papers.push(p);
    log(sample
      ? `[导入] ${name}（示例模式：内置教学样例，带完整教学材料）`
      : `[导入] ${name}（示例模式：不读取真实文件，仅登记；没有教学材料，不会假装生成摘要）`);
    return { ok: true, duplicate: false, slug: p.slug, title, possible: [] };
  }

  async function importRis(text) {
    const count = (String(text || '').match(/^TY\s{1,2}-/gm) || []).length;
    if (!count) return { error: '示例模式：RIS 文本里没找到以 TY  - 开头的记录' };
    log(`[题录] 示例模式解析到 ${count} 条 RIS（不写入真实库）`);
    return { ok: true, parsed: count, added: 0, skipped: count, possible: [], demo: true };
  }

  async function importBibtex(text) {
    const count = (String(text || '').match(/@\w+\s*\{/g) || []).length;
    if (!count) return { error: '示例模式：BibTeX 文本里没找到 @article{…} 形式的记录' };
    log(`[题录] 示例模式解析到 ${count} 条 BibTeX（不写入真实库）`);
    return { ok: true, parsed: count, added: 0, skipped: count, possible: [], demo: true };
  }

  async function cnkiCollect() {
    collected = DEMO_CNKI.map((r) => ({ ...r, duplicate: papers.some((p) => p.title === r.title) }));
    return { rows: collected, count: collected.length, demo: true };
  }

  async function cnkiPick(titles) {
    const picked = collected.filter((r) => titles.includes(r.title));
    return runJob(`下载勾选 ${picked.length} 篇（示例演示）`, async (token) => {
      for (const row of picked) {
        if (cancelFlag || token !== runToken) break;
        if (!(await step(token, row.title, row.title))) break;
        if (papers.some((p) => p.title === row.title)) { log(`[跳过] ${row.title}：已在清单里`); continue; }
        const seed = {
          slug: 'demo-cnki-' + (papers.length + 1), title: row.title, author: row.author, category: row.category,
          source: row.source, date: row.date, database: row.database,
          template: row.template || settings.summaryTemplate, conf: row.conf || '中', lang: row.lang || 'zh',
          meta: row.meta || null, pages: row.pages || [], quotes: row.quotes || [],
        };
        const p = buildPaper(seed, papers.length, false);
        papers.push(p);
        log(`[下载] ${row.title} → pdf/${row.category}/（示例演示，不会真的打开知网）`);
      }
      if (token === runToken) log('示例演示结束：没有真实访问知网。');
    });
  }

  async function compare(slugs) {
    const rows = slugs.map((slug) => papers.find((p) => p.slug === slug)).filter(Boolean);
    const fields = [['research_question', '研究问题'], ['method', '方法'], ['data_and_sample', '材料或样本'], ['findings', '主要结论'], ['limitations', '局限']];
    const matrix = {
      fields: fields.map(([key, label]) => ({ key, label })),
      rows: rows.map((p) => {
        const okSummary = !!(p.has_summary && p._withSummary && hasTeachingMaterial(p._seed));
        const m = okSummary ? p._seed.meta : {};
        const f = {};
        fields.forEach(([key]) => {
          let v = m[key];
          if (Array.isArray(v)) v = v.join('；');
          f[key] = String(v || '').trim() || (okSummary ? '原文未说明' : '缺少摘要');
        });
        return { slug: p.slug, title: p.title, author: p.author, category: p.category, date: p.date, has_summary: okSummary, template: p.template, fields: f };
      }),
    };
    const same = slugs.length === DEMO_ANALYSIS.slugs.length && DEMO_ANALYSIS.slugs.every((s) => slugs.includes(s));
    if (!same) {
      return { matrix, analysis: null, sample: true, error: '示例模式只为「数智时代高校跨媒介美术教学…」「高校美育“顺应壁垒”研究」「国内电影计算神经美学的受众计量…」三篇内置了教学样例分析；其他组合只展示对比矩阵。真实模式由模型按你所选文献生成。' };
    }
    const analysis = JSON.parse(JSON.stringify(DEMO_ANALYSIS));
    const verify = (item) => {
      item.evidence = (item.evidence || []).map((ev) => {
        const p = papers.find((x) => x.slug === ev.slug);
        const hit = p ? locate(p._seed.pages, ev.quote) : { matched: false, page: null };
        return {
          ...ev, matched: hit.matched, page: hit.page,
          match_kind: hit.matched ? 'exact' : 'none',
          status: hit.matched ? 'verified' : 'pending',
        };
      });
      item.grounded = item.evidence.some((e) => e.match_kind === 'exact');
      return item;
    };
    ['common', 'conflicts', 'gaps'].forEach((k) => { analysis[k] = analysis[k].map(verify); });
    return { matrix, analysis, sample: true, model: '示例模式（教学样例）', generated_at: now() };
  }

  return {
    isDemo: true,
    loadScenario,
    get scenario() { return scenario; },
    state,
    job: jobSnapshot,
    async health() {
      const at = new Date().toTimeString().slice(0, 8);
      const items = [
        { id: 'library', label: '文献库目录', status: 'off', detail: '示例模式不读写本地目录', next: '启动 Folio.app 后检测真实目录', checked_at: at },
        { id: 'endpoint', label: '模型端点', status: 'unconfigured', detail: '示例模式不调用模型', next: '启动本地程序并在设置里填 key', checked_at: at },
        { id: 'browser', label: '浏览器通道（知网下载）', status: 'off', detail: '示例模式不会打开知网', next: '真实模式使用本机 Chrome / Safari', checked_at: at },
        { id: 'zotero', label: 'Zotero', status: settings.zoteroOn ? 'unverified' : 'off', detail: settings.zoteroOn ? '示例模式未连接 Zotero' : '未启用', next: '真实模式填 key 后会实际连接', checked_at: at },
        { id: 'obsidian', label: 'Obsidian', status: settings.obsidianOn ? 'unverified' : 'off', detail: settings.obsidianOn ? `示例配置：${settings.vault}` : '未启用', next: '真实模式会检测目录是否存在且可写', checked_at: at },
        { id: 'pdf', label: 'pdf/ 目录', status: 'off', detail: '示例模式不读取 PDF', next: '真实模式显示实际 PDF 数量', checked_at: at },
      ];
      return { at, items, demo: true };
    },
    async settings() {
      return {
        config_path: '(示例模式)', env_path: '(示例模式)', library_root: settings.root, topic: settings.topic,
        base_url: settings.baseUrl, model: settings.model, api_key_hint: settings.apiKeySaved ? '••••••••' : '', has_api_key: settings.apiKeySaved,
        zotero_enabled: settings.zoteroOn, zotero_user_id: settings.zoteroUser, zotero_key_hint: settings.zoteroKeySaved ? '••••••••' : '', has_zotero_key: settings.zoteroKeySaved,
        obsidian_enabled: settings.obsidianOn, obsidian_vault: settings.vault, obsidian_root: settings.obsRoot,
        translate_enabled: settings.translateOn, translate_backfill: settings.translateBackfill, summary_template: settings.summaryTemplate,
        detected_vault: '', demo: true,
      };
    },
    async saveSettings(data) {
      const saved = [];
      if (data.library_root) { settings.root = data.library_root; saved.push('文献库目录'); }
      if (data.topic) { settings.topic = data.topic; saved.push('主题名'); }
      if (data.base_url) { settings.baseUrl = data.base_url; saved.push('模型地址'); }
      if (data.model) { settings.model = data.model; saved.push('模型名'); }
      if (data.api_key) { settings.apiKeySaved = true; saved.push('模型 key'); }
      if ('zotero_enabled' in data) { settings.zoteroOn = !!data.zotero_enabled; saved.push('Zotero 开关'); }
      if (data.zotero_user_id) { settings.zoteroUser = data.zotero_user_id; saved.push('Zotero userID'); }
      if (data.zotero_key) { settings.zoteroKeySaved = true; saved.push('Zotero key'); }
      if ('obsidian_enabled' in data) { settings.obsidianOn = !!data.obsidian_enabled; saved.push('Obsidian 开关'); }
      if (data.obsidian_vault) { settings.vault = data.obsidian_vault; saved.push('Obsidian 库路径'); }
      if (data.obsidian_root) { settings.obsRoot = data.obsidian_root; saved.push('Obsidian 目录名'); }
      if ('translate_enabled' in data) { settings.translateOn = !!data.translate_enabled; saved.push('全文翻译开关'); }
      if ('translate_backfill' in data) { settings.translateBackfill = !!data.translate_backfill; saved.push('旧文献补译策略'); }
      if (data.summary_template) { settings.summaryTemplate = data.summary_template; saved.push('默认摘要模板'); }
      return { saved, demo: true, settings: await this.settings() };
    },
    async testModel() { return { ok: false, code: 'demo', error: '示例模式不调用模型；启动本地程序并配置 key 后可测试真实连接。' }; },
    runStage, runAll, cancel, waitIdle,
    importPdf, importRis, importBibtex, cnkiCollect, cnkiPick,
    async scan() { log('示例模式：没有可扫描的真实目录'); return { started: false, error: '示例模式没有可扫描的真实 pdf/ 目录' }; },
    compare,
    async merge() { return { error: '示例模式没有重复项' }; },
    async clearData(confirm) {
      if (confirm !== 'DELETE') return { error: '需要确认：请输入 DELETE' };
      const n = papers.length;
      loadScenario('empty');
      return { ok: true, counts: { md: n, meta: n, notes: 0, figures: 0, state: 1 }, demo: true };
    },
    paperDetail,
    async saveNotes(slug, notes) {
      const u = userOf(slug); u.notes = notes; u.updated_at = now();
      const p = papers.find((x) => x.slug === slug);
      if (p) { p.has_user_notes = !!notes.trim(); if (p.note_path) p.note_stale = true; }
      return { ok: true, notes, updated_at: u.updated_at };
    },
    async saveSummaryEdit(slug, markdown) {
      if (!String(markdown || '').trim()) return { error: '摘要不能为空；要恢复生成版本请点「恢复生成版本」' };
      const u = userOf(slug); u.summary_edit = markdown; u.updated_at = now();
      const p = papers.find((x) => x.slug === slug);
      if (p) { p.has_summary_edit = true; if (p.note_path) p.note_stale = true; }
      return { ok: true, summary_edit: markdown, updated_at: u.updated_at };
    },
    async restoreSummary(slug) {
      const u = userOf(slug); u.summary_edit = ''; u.updated_at = now();
      const p = papers.find((x) => x.slug === slug);
      if (p) { p.has_summary_edit = false; if (p.note_path) p.note_stale = true; }
      return { ok: true, updated_at: u.updated_at };
    },
    async setEvidence(slug, key, status) {
      const u = userOf(slug); const k = String(key);
      if (status === 'reset') delete u.evidence[k]; else u.evidence[k] = status;
      u.updated_at = now();
      const p = papers.find((x) => x.slug === slug);
      if (p && p.note_path) p.note_stale = true;
      return { ok: true, evidence: u.evidence, updated_at: u.updated_at };
    },
    async setTemplate(slug, tpl) { const p = papers.find((x) => x.slug === slug); if (p) p.template = tpl; return { ok: true, template: tpl }; },
    async zh(slug) { const p = papers.find((x) => x.slug === slug); if (!p || !p.has_zh) return null; return `（示例译文）\n\n${p._seed.pages.join('\n\n')}`; },
    exportMarkdown(slug) {
      const p = papers.find((x) => x.slug === slug);
      if (!p) return '';
      const d = paperDetail(slug);
      const L = [`# ${p.title}`, '', `- **作者**：${p.author}`, `- **来源**：${p.source}`, `- **年份**：${p.date}`, `- **分类**：${p.category}`, `- **导出时间**：${now()}`, ''];
      if (d.summary_edited) L.push('> 说明：以下摘要包含用户手工修订；生成版本见附录。', '');
      L.push(d.summary_effective || '（尚未生成摘要）', '');
      if (d.evidence.length) {
        L.push('## 证据核对', '');
        d.evidence.forEach((e) => L.push(`- [${e.label || '待核对'}] ${e.text}（${e.page ? `PDF 第 ${e.page} 页` : '未在正文中定位'}）`));
        L.push('', '> 状态说明：原文匹配=自动逐字核对（仍建议人工复核）；人工确认 / 存疑=手工标记；待核对=相似候选或未定位。', '');
      }
      if (d.user.notes.trim()) L.push('## 个人笔记', '', d.user.notes.trim(), '');
      if (d.summary_edited && d.summary_generated) L.push('---', '', '## 附录：模型生成版本（未修订）', '', d.summary_generated, '');
      L.push('---', '', '示例模式导出（示例数据）；缺失字段未做补造。', '');
      return L.join('\n');
    },
    exportAll() {
      return papers.map((p) => this.exportMarkdown(p.slug)).join('\n\n---\n\n');
    },
    exportRis(slug) {
      const p = papers.find((x) => x.slug === slug) || {};
      const cat = p.category || '';
      const ty = cat.includes('学位') ? 'THES' : cat.includes('会议') ? 'CPAPER' : cat.includes('报纸') ? 'NEWS' : cat.includes('图书') ? 'BOOK' : 'JOUR';
      const L = [`TY  - ${ty}`, `TI  - ${p.title || ''}`];
      String(p.author || '').split(/\s*[;；]\s*/).filter(Boolean).forEach((a) => L.push(`AU  - ${a}`));
      if (p.date) L.push(`PY  - ${String(p.date).slice(0, 4)}`);
      if (p.source) L.push(`JO  - ${p.source}`);
      L.push('ER  - ');
      return L.join('\n') + '\n';
    },
    exportBibtex(slug) {
      const p = papers.find((x) => x.slug === slug) || {};
      const cat = p.category || '';
      const kind = cat.includes('学位') ? 'phdthesis' : cat.includes('会议') ? 'inproceedings' : cat.includes('图书') ? 'book' : cat.includes('报纸') ? 'misc' : 'article';
      const authors = String(p.author || '').split(/\s*[;；]\s*/).filter(Boolean).join(' and ');
      const key = String(p.slug || 'folio').replace(/[^A-Za-z0-9_:.-]/g, '-') || 'folio';
      const lines = [`  title = {${p.title || ''}}`];
      if (authors) lines.push(`  author = {${authors}}`);
      if (p.date) lines.push(`  year = {${String(p.date).slice(0, 4)}}`);
      if (p.source) {
        const field = kind === 'article' ? 'journal' : kind === 'inproceedings' ? 'booktitle' : kind === 'phdthesis' ? 'school' : kind === 'book' ? 'publisher' : 'howpublished';
        lines.push(`  ${field} = {${p.source}}`);
      }
      return `@${kind}{${key},\n${lines.join(',\n')}\n}\n`;
    },
    exportAllRis() { return papers.map((p) => this.exportRis(p.slug)).join('\n'); },
    exportAllBibtex() { return papers.map((p) => this.exportBibtex(p.slug)).join('\n'); },
    pdfUrl() { return ''; },
    get collected() { return collected; },
  };
})();
