// =======================================================
// 【首页 Tab3：宝藏路线 · 卡片 Mock 数据】
// 用途：首页 Tab3「宝藏路线」展示用的路线卡片数据
// 注意：GeoJSON 路线数据在同目录 mockRoutes.js，请勿混淆
// =======================================================

export const mockTreasureRoutes = [
  {
    id: 'route_001',
    title: '🏯 老成都烟火一日游',
    subtitle: '穿越三千年，品味蓉城烟火',
    coverImage: 'https://img0.baidu.com/it/u=3603518344,2683314560&fm=253&fmt=auto',
    totalDuration: '6 小时',
    totalMinutes: 360,
    spotCount: 4,
    category: 'humanities',
    tips: ['📍 宽窄巷子建议错峰10:30后', '⏱️ 武侯祠讲解约40min，可蹭旅行团', '🚫 锦里20:00后人潮退散，氛围最佳'],
    pois: [
      { id: 'poi_001', name: '宽窄巷子', lon: 104.053307, lat: 30.663869, stayDuration: 90 },
      { id: 'poi_006', name: '杜甫草堂博物馆', lon: 104.041285, lat: 30.665565, stayDuration: 60 },
      { id: 'poi_003', name: '武侯祠博物馆', lon: 104.047992, lat: 30.646168, stayDuration: 60 },
      { id: 'poi_002', name: '锦里古街', lon: 104.049828, lat: 30.645994, stayDuration: 120 }
    ]
  },
  {
    id: 'route_002',
    title: '🐼 自然萌宠半日游',
    subtitle: '熊猫基地 + 太古里文艺午后',
    coverImage: 'https://img1.baidu.com/it/u=1801457029,2887739766&fm=253&fmt=auto',
    totalDuration: '4.5 小时',
    totalMinutes: 270,
    spotCount: 3,
    category: 'nature',
    tips: ['🐼 熊猫上午10点最活跃', '🚇 熊猫基地无直达地铁，建议打车', '🛍️ 太古里方所书店适合歇脚'],
    pois: [
      { id: 'poi_004', name: '大熊猫繁育研究基地', lon: 104.138176, lat: 30.740573, stayDuration: 150 },
      { id: 'poi_007', name: '合江亭', lon: 104.088919, lat: 30.644692, stayDuration: 30 },
      { id: 'poi_008', name: '太古里方所', lon: 104.082182, lat: 30.656851, stayDuration: 90 }
    ]
  },
  {
    id: 'route_003',
    title: '🍜 美食地铁环线',
    subtitle: '春熙路 → 锦里 → 宽窄巷子',
    coverImage: 'https://img2.baidu.com/it/u=2634432025,2856699283&fm=253&fmt=auto',
    totalDuration: '3.5 小时',
    totalMinutes: 210,
    spotCount: 3,
    category: 'food',
    tips: ['🚇 全程地铁可达，推荐天府通', '🍢 春熙路小龙坎需排队', '🥟 锦里小吃多，建议少量多次'],
    pois: [
      { id: 'poi_005', name: '春熙路商圈', lon: 104.077774, lat: 30.655544, stayDuration: 60 },
      { id: 'poi_002', name: '锦里古街', lon: 104.049828, lat: 30.645994, stayDuration: 90 },
      { id: 'poi_001', name: '宽窄巷子', lon: 104.053307, lat: 30.663869, stayDuration: 60 }
    ]
  }
]