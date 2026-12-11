/**
 * 宝藏路线 · 前端静态配置
 * 后续新增路线追加一个对象即可
 */

export const mockTreasureRoutes = [
  // ========== 路线 1：老成都烟火一日游（人文古迹） ==========
  {
    id: 'rt_fireworks_1d',
    title: '老成都烟火一日游',
    subtitle: '从杜甫草堂到宽窄巷子，穿越千年诗韵与市井烟火',
    category: 'humanities',
    coverImage: 'https://images.unsplash.com/photo-1599940824399-b87987ceb72a?w=800&q=80',
    totalDuration: '8小时',
    spotCount: 6,
    pois: [
      { id: 'poi_dufu',    name: '杜甫草堂',   lon: 104.0419, lat: 30.6658, stayDuration: 120 },
      { id: 'poi_pavilion', name: '望江楼公园', lon: 104.0987, lat: 30.6298, stayDuration: 60 },
      { id: 'poi_culture', name: '四川博物院', lon: 104.0384, lat: 30.6681, stayDuration: 90 },
      { id: 'poi_wuhou',   name: '武侯祠博物馆', lon: 104.0903, lat: 30.6411, stayDuration: 90 },
      { id: 'poi_kuanzhai', name: '宽窄巷子',   lon: 104.0584, lat: 30.6737, stayDuration: 120 },
      { id: 'poi_jinli',   name: '锦里古街',   lon: 104.0901, lat: 30.6395, stayDuration: 90 }
    ],
    tips: [
      '🚫 杜甫草堂上午9点前游客较少，建议早到避峰',
      '🍜 宽窄巷子美食推荐：三大炮、钟水饺',
      '🎟️ 武侯祠与锦里相邻，可安排在下午连游',
      '⛅ 全程步行约 12km，建议穿舒适鞋'
    ]
  },

  // ========== 路线 2：自然萌宠半日游（自然风光） ==========
  {
    id: 'rt_nature_pets',
    title: '自然萌宠半日游',
    subtitle: '熊猫卖萌 + 浣花溪吸氧，亲子友好的治愈之旅',
    category: 'nature',
    coverImage: 'https://images.unsplash.com/photo-1564349683136-77e08dba1ef7?w=800&q=80',
    totalDuration: '4小时',
    spotCount: 3,
    pois: [
      { id: 'poi_panda',   name: '成都大熊猫繁育研究基地', lon: 104.1413, lat: 30.7334, stayDuration: 180 },
      { id: 'poi_huaxi',   name: '浣花溪公园',              lon: 104.0422, lat: 30.6639, stayDuration: 90 },
      { id: 'poi_dufu2',   name: '杜甫草堂（可选）',         lon: 104.0419, lat: 30.6658, stayDuration: 60 }
    ],
    tips: [
      '🐼 熊猫基地上午8:30-11:00最活跃，建议早到',
      '🚌 熊猫基地距市区较远，建议打车或景区直通车',
      '🌳 浣花溪公园绿道适合亲子骑行，可租共享单车'
    ]
  },

  // ========== 路线 3：美食地铁环线（美食休闲） ==========
  {
    id: 'rt_food_metro',
    title: '美食地铁环线',
    subtitle: '搭地铁吃遍成都，从火锅到串串一网打尽',
    category: 'food',
    coverImage: 'https://images.unsplash.com/photo-1552611052-33e04de081de?w=800&q=80',
    totalDuration: '6小时',
    spotCount: 5,
    pois: [
      { id: 'poi_chunxi',  name: '春熙路商圈',   lon: 104.0814, lat: 30.6533, stayDuration: 60 },
      { id: 'poi_jiefang', name: '建设路美食街', lon: 104.1036, lat: 30.6788, stayDuration: 90 },
      { id: 'poi_kuanzhai2', name: '宽窄巷子',   lon: 104.0584, lat: 30.6737, stayDuration: 120 },
      { id: 'poi_hehuachi', name: '荷花池商圈',   lon: 104.0681, lat: 30.6908, stayDuration: 60 },
      { id: 'poi_taikoo',  name: '太古里',       lon: 104.0838, lat: 30.6506, stayDuration: 90 }
    ],
    tips: [
      '🚇 全程坐地铁，1号线 + 2号线 + 3号线即可覆盖',
      '🍲 建设路推荐：叶婆婆钵钵鸡、小龙翻大江火锅',
      '🧋 春熙路/太古里商圈集中，适合买特产伴手礼',
      '💰 总预算约 200-300元/人（含地铁+美食）'
    ]
  }
]