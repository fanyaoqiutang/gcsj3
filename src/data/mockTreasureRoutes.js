// =======================================================
// 【首页 Tab3：宝藏路线 · 卡片数据】
// ⚠️ 所有 POI 字段严格对齐 src/data/chengduPOI_WGS84.csv（GCJ-02 坐标）
//    名称必须与后端 scenic_spot 表一致，保证导入行程时勾选框能精准同步
// =======================================================

export const mockTreasureRoutes = [
  {
    id: 'route_001',
    title: '🏯 老成都文化一日游',
    subtitle: '从市井烟火到三国豪情，深度品味蓉城古韵',
    coverImage: 'https://img0.baidu.com/it/u=3603518344,2683314560&fm=253&fmt=auto',
    totalDuration: '6 小时',
    totalMinutes: 360,
    spotCount: 5,
    category: 'humanities',
    tips: [
      '📍 宽窄巷子建议 10:30 后错峰进入，人流较少',
      '⛩️ 青羊宫是成都唯一仍在使用的古道观，票价仅 10 元',
      '📜 杜甫草堂与浣花溪公园相通，可一并游览',
      '🎭 锦里 19:00 后有川剧变脸表演，票价 58 元起',
      '🏛️ 武侯祠博物馆讲解可蹭旅行团，听三国故事更入戏'
    ],
    pois: [
      { id: 'tr_001_1', name: '宽窄巷子',             lon: 104.053314, lat: 30.663876, stayDuration: 90  },
      { id: 'tr_001_2', name: '青羊宫',               lon: 104.042656, lat: 30.661530, stayDuration: 45  },
      { id: 'tr_001_3', name: '成都杜甫草堂博物馆',   lon: 104.028526, lat: 30.660105, stayDuration: 90  },
      { id: 'tr_001_4', name: '锦里古街',             lon: 104.048965, lat: 30.647507, stayDuration: 90  },
      { id: 'tr_001_5', name: '成都武侯祠博物馆',     lon: 104.048004, lat: 30.646215, stayDuration: 60  }
    ]
  },
  {
    id: 'route_002',
    title: '🐼 熊猫萌宠 + 文艺半日游',
    subtitle: '上午撸熊猫，下午逛东郊记忆和春熙路',
    coverImage: 'https://img1.baidu.com/it/u=1801457029,2887739766&fm=253&fmt=auto',
    totalDuration: '5.5 小时',
    totalMinutes: 330,
    spotCount: 4,
    category: 'nature',
    tips: [
      '🐼 熊猫上午 9:00-11:00 最活跃，下午大多在睡觉',
      '🚌 熊猫基地建议从南大门进，南大门有地铁熊猫大道站',
      '🎨 东郊记忆是老工业遗址改造，拍照非常出片',
      '🛍️ 春熙路步行街靠近太古里，奢侈品+小吃一条龙',
      '🛕 古大圣慈寺藏在太古里旁，闹中取静的唐代古刹'
    ],
    pois: [
      { id: 'tr_002_1', name: '成都大熊猫繁育研究基地',     lon: 104.143768, lat: 30.736643, stayDuration: 150 },
      { id: 'tr_002_2', name: '东郊记忆·成都国际时尚产业园', lon: 104.122887, lat: 30.668718, stayDuration: 60  },
      { id: 'tr_002_3', name: '春熙路步行街',               lon: 104.078911, lat: 30.655006, stayDuration: 60  },
      { id: 'tr_002_4', name: '古大圣慈寺',                 lon: 104.083794, lat: 30.654264, stayDuration: 60  }
    ]
  },
  {
    id: 'route_003',
    title: '🍜 美食街区深度打卡',
    subtitle: '春熙路 → 文殊院 → 宽窄巷子 → 锦里，一路吃到底',
    coverImage: 'https://img2.baidu.com/it/u=2634432025,2856699283&fm=253&fmt=auto',
    totalDuration: '5 小时',
    totalMinutes: 300,
    spotCount: 4,
    category: 'food',
    tips: [
      '🚇 全程地铁 2/3/4 号线可达，推荐天府通乘车码',
      '🍢 春熙路小龙坎火锅、陈麻婆豆腐必吃',
      '🥟 文殊院旁的龙抄手总店值得一去',
      '🧋 宽窄巷子的茶铺可以体验盖碗茶掏耳朵',
      '🍡 锦里小吃街建议少量多次，每种尝一口就好'
    ],
    pois: [
      { id: 'tr_003_1', name: '春熙路步行街',   lon: 104.078911, lat: 30.655006, stayDuration: 75  },
      { id: 'tr_003_2', name: '成都市文殊院',   lon: 104.072510, lat: 30.675425, stayDuration: 60  },
      { id: 'tr_003_3', name: '宽窄巷子',       lon: 104.053314, lat: 30.663876, stayDuration: 90  },
      { id: 'tr_003_4', name: '锦里古街',       lon: 104.048965, lat: 30.647507, stayDuration: 75  }
    ]
  },
  {
    id: 'route_004',
    title: '🌳 公园休闲慢生活',
    subtitle: '人民公园鹤鸣茶社 → 浣花溪 → 望江楼，体验成都慢生活',
    coverImage: 'https://img2.baidu.com/it/u=2647031588,3686491036&fm=253&fmt=auto',
    totalDuration: '4 小时',
    totalMinutes: 240,
    spotCount: 3,
    category: 'nature',
    tips: [
      '🍵 人民公园鹤鸣茶社坐竹椅盖碗茶，体验真正的成都慢生活',
      '🦋 浣花溪公园植被茂盛，适合散步赏花',
      '📖 望江楼公园是女诗人薛涛故居，文化气息浓厚',
      '💐 三圣花乡四季有花，拍照好去处',
      '☕ 沿途咖啡馆多，随时可以停下来歇脚'
    ],
    pois: [
      { id: 'tr_004_1', name: '四川省成都市人民公园', lon: 104.057632, lat: 30.657011, stayDuration: 90  },
      { id: 'tr_004_2', name: '浣花溪公园',           lon: 104.029007, lat: 30.657198, stayDuration: 90  },
      { id: 'tr_004_3', name: '望江楼公园',           lon: 104.092148, lat: 30.629257, stayDuration: 60  }
    ]
  }
]