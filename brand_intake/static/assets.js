'use strict';
// Optional suggestions from GEO. Custom descriptions are always accepted.
const industries=[
  {
    name: '本地生活与门店服务',
    children: [
      '餐饮门店',
      '饮品甜品',
      '美容美发美甲',
      '非医疗养生按摩',
      '健身运动门店',
      '宠物服务门店',
      '汽车维修与养护',
      '家政保洁',
      '洗衣洗护',
      '摄影婚庆与礼仪',
      '亲子游乐与儿童服务',
      '维修回收与便民服务',
      '其他本地生活服务',
    ],
  },
  {
    name: '消费品牌与零售',
    children: [
      '食品饮料品牌',
      '美妆护肤与个护',
      '服装服饰',
      '鞋靴箱包',
      '珠宝钟表与配饰',
      '家居日用与清洁用品',
      '母婴用品与玩具',
      '文具图书与文创商品',
      '运动户外用品',
      '家具与家居用品',
      '汽车、摩托车与出行装备',
      '礼品鲜花与园艺消费品',
      '综合零售与商超',
      '专业零售与电商店铺',
      '眼镜与个人用品',
      '其他消费品牌与零售',
    ],
  },
  {
    name: '电子产品与智能设备',
    children: [
      '手机与配件',
      '电脑与办公硬件',
      '影音娱乐设备',
      '数码影像',
      '智能穿戴',
      '智能家居设备',
      '家电与厨房电器',
      '网络与通信设备',
      '安防监控设备',
      '车载电子与充电设备',
      '商用电子与收银设备',
      '机器人与无人机',
      '存储配件与数码周边',
      '其他电子产品与智能设备',
    ],
  },
  {
    name: '医疗健康与康养',
    children: ['医疗服务', '健康管理', '康复护理', '养老与康养', '心理健康', '其他医疗健康与康养'],
  },
  {
    name: '教育培训与知识服务',
    children: [
      'K12 教育',
      '职业教育',
      '语言培训',
      '艺术体育培训',
      '留学与升学',
      '知识付费',
      '其他教育培训与知识服务',
    ],
  },
  {
    name: '企业服务与专业服务',
    children: [
      '法律咨询',
      '财税服务',
      '人力资源',
      '广告营销',
      '设计咨询',
      '管理咨询',
      '其他企业服务与专业服务',
    ],
  },
  {
    name: '软件与数字服务',
    children: ['SaaS 软件', '移动应用', '网站与小程序', '数据与 AI 服务', 'IT 运维', '其他软件与数字服务'],
  },
  {
    name: '地产、装修与工程建设',
    children: ['房产中介', '装修设计', '建筑材料', '工程施工', '物业管理', '其他地产、装修与工程建设'],
  },
  {
    name: '工业制造与供应链',
    children: ['工业设备', '电子制造', '机械设备', '原材料', '物流与供应链', '其他工业制造与供应链'],
  },
  {
    name: '农业与农产品',
    children: ['种植养殖', '农产品加工', '农业机械', '农资服务', '其他农业与农产品'],
  },
  {
    name: '文化传媒与内容创意',
    children: ['影视制作', '广告传媒', 'MCN 与内容创作', '出版与版权', '活动策划', '其他文化传媒与内容创意'],
  },
  {
    name: '旅游住宿与交通出行',
    children: ['酒店民宿', '旅行社', '景区乐园', '交通出行', '其他旅游住宿与交通出行'],
  },
  {
    name: '金融与保险服务',
    children: ['银行服务', '保险服务', '证券与投资', '融资租赁', '其他金融与保险服务'],
  },
];
const drawings=["<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 156 114\"><ellipse cx=\"78\" cy=\"98\" rx=\"61\" ry=\"7\" fill=\"#89714c\" opacity=\".10\"/><g stroke-linecap=\"round\" stroke-linejoin=\"round\"><g fill=\"#61381f\"><path d=\"M49 45h8l-3 41-4 1zM116 46l3 42 4-2 1-42zM32 54l-1 43h5l5-42M99 57l5 44h5V56\"/></g><path fill=\"#b07240\" d=\"M31 57h4l-2 40h-3zm68 0h6l1 44h-4zm16-8h4l2 39h-4zM47 47h4v39h-4z\"/><path fill=\"#774827\" d=\"m21 42 87 5 29-9v9l-31 15-85-12z\"/><path fill=\"#ad6934\" d=\"m21 42 84 8 1 12-85-12z\"/><path fill=\"#e0a362\" d=\"m20 42 33-12 85 7-32 14z\"/><path fill=\"#a36736\" d=\"m20 42 86 9v4l-86-9z\"/><path fill=\"#87502b\" d=\"m106 51 32-14v4l-32 14z\"/><path fill=\"none\" stroke=\"#c2864d\" d=\"m37 38 66 6m-40-9 41 3M45 42l23 2\"/></g></svg>","<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 156 114\"><ellipse cx=\"78\" cy=\"98\" rx=\"38\" ry=\"7\" fill=\"#89714c\" opacity=\".10\"/><g stroke-linecap=\"round\" stroke-linejoin=\"round\"><path fill=\"none\" stroke=\"#754626\" stroke-width=\"5\" d=\"m50 31 7 53m36-55 5 57m-37-26-3 38m40-36 5 38\"/><path fill=\"none\" stroke=\"#ad6639\" stroke-width=\"4.5\" d=\"M49 25l6 59m10-20-5 34m29-72 6 59m-6-21 6 37\"/><path fill=\"#7c4926\" d=\"M46 23q19-10 49-1l2 12q-26-4-48 3z\"/><path fill=\"#d39855\" d=\"M45 21q20-11 50-1v11q-23-5-48 2z\"/><path fill=\"#a06131\" d=\"m49 61 34-6 27 6-1 6-26 7-34-6z\"/><path fill=\"#db9c59\" d=\"m49 60 22-8 38 8-28 8z\"/><path fill=\"#9b8263\" d=\"m51 60 1-6q0-3 5-3l40 2q10 0 10 6l-27 8z\"/><path fill=\"#efdfbc\" d=\"m51 56 18-6q3-1 7 0l24 3q5 1 6 4l-23 6h-7z\"/><path stroke=\"#b27340\" stroke-width=\"1\" d=\"M52 27q21-6 37-2\" fill=\"none\"/></g></svg>","<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 156 114\"><ellipse cx=\"78\" cy=\"98\" rx=\"64\" ry=\"7\" fill=\"#89714c\" opacity=\".10\"/><g stroke-linecap=\"round\" stroke-linejoin=\"round\"><path fill=\"#69422d\" d=\"M23 60h6v31h-6zm51 21h6v21h-6zm54-8h6v19h-6z\"/><path fill=\"#986039\" d=\"M18 73V34q0-6 6-6l65-6q6 0 6 8v40z\"/><path fill=\"#c58a54\" d=\"M22 75V36q0-6 6-6l61-6q4 0 4 6v40z\"/><path fill=\"#b8804f\" d=\"m19 61 76-7 46 25v8L76 96 19 81z\"/><path fill=\"#7b4a2a\" d=\"m76 88 65-9v9l-65 9z\"/><path fill=\"#e5cb9f\" d=\"m23 64 1-9 64-6 50 18 1 12-65 11-51-16z\"/><path fill=\"#fcf0da\" d=\"m23 55 68-9 47 21-62 11z\"/><path fill=\"#f3e4c9\" stroke=\"#dfc9ab\" d=\"m30 55-1-13q0-4 4-4l20-2q6 0 6 5l4 10q-18 1-33 4zm33-4-4-13q0-4 4-4l19-2q6-1 7 4l6 12z\"/><path fill=\"#789184\" d=\"m43 62 65-9 31 13v14L75 91 43 81z\"/><path fill=\"#9bb2a2\" d=\"m43 62 65-10 31 14-64 11z\"/><path fill=\"#537565\" d=\"m75 77 64-11v14L75 91z\"/><path fill=\"#b5c8b9\" d=\"m41 62 64-11 6 2-64 12-1 16-5-1z\"/></g></svg>","<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 156 114\"><ellipse cx=\"78\" cy=\"98\" rx=\"66\" ry=\"7\" fill=\"#89714c\" opacity=\".10\"/><g stroke-linecap=\"round\" stroke-linejoin=\"round\"><path fill=\"#6c4a2b\" d=\"M26 76h7l-2 18h-5zm80 3h6l-1 20h-5zm21-8h6l-1 19h-5z\"/><path fill=\"#557466\" d=\"M22 72V41q0-11 11-11l90 4q9 0 9 10v34l-16 13-89-6z\"/><path fill=\"#8ba494\" d=\"M25 69V41q0-9 9-9l35 2q6 0 6 7v23zm52-3V42q0-9 9-7l35 1q7 0 7 9v17l-16 9z\"/><path fill=\"#668575\" d=\"m25 60 95 5-4 26-91-5z\"/><path fill=\"#a6baaa\" d=\"M23 66q0-4 9-6l12-2 44 1-15 11-49-2zm54 5 13-11 33 1 7 8-14 6z\"/><path fill=\"#769382\" d=\"M25 67l49 2v10l-49-3zm51 3 40 4v8l-40-3z\"/><path fill=\"#648374\" d=\"M13 78V58q0-7 8-7h5l8 6v28l-14-1q-7 0-7-6zm98 12V64q0-6 6-8l14-4q11-1 11 7v19l-19 13z\"/><path fill=\"#91aa9a\" d=\"M13 77V58q0-5 6-5l7 1q5 1 5 6v25l-11-1q-7 0-7-7zm98 11V64q0-6 7-6l7 1v30q-4 5-14 2z\"/><path fill=\"#ab7444\" d=\"m35 45 22-5 7 20-19 7z\"/><path fill=\"#e3ab68\" d=\"m33 43 22-4 6 20-20 6z\"/><path fill=\"#e5dcc4\" d=\"m93 43 19 4-3 19-19-3z\"/></g></svg>"];
const heroArt="<div id=\"hero\"><div class=\"round\"></div><div class=\"light\"><svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 112 150\"><g fill=\"none\" stroke=\"#6b5b3e\" stroke-width=\"2.6\"><path d=\"M28 140V43Q28 16 67 24l5 7\"/><ellipse cx=\"28\" cy=\"141\" rx=\"15\" ry=\"2\" fill=\"#6b5b3e\"/></g><path fill=\"#e99359\" d=\"M56 53a18 19 0 0 1 32-17l5 8-36 11Z\"/><path d=\"M57 55l36-11\" stroke=\"#bd6339\" stroke-width=\"2\"/></svg></div><div class=\"bike\"><svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 156 114\"><ellipse cx=\"78\" cy=\"98\" rx=\"66\" ry=\"7\" fill=\"#89714c\" opacity=\".10\"/><g stroke-linecap=\"round\" stroke-linejoin=\"round\"><path fill=\"#6c4a2b\" d=\"M26 76h7l-2 18h-5zm80 3h6l-1 20h-5zm21-8h6l-1 19h-5z\"/><path fill=\"#557466\" d=\"M22 72V41q0-11 11-11l90 4q9 0 9 10v34l-16 13-89-6z\"/><path fill=\"#8ba494\" d=\"M25 69V41q0-9 9-9l35 2q6 0 6 7v23zm52-3V42q0-9 9-7l35 1q7 0 7 9v17l-16 9z\"/><path fill=\"#668575\" d=\"m25 60 95 5-4 26-91-5z\"/><path fill=\"#a6baaa\" d=\"M23 66q0-4 9-6l12-2 44 1-15 11-49-2zm54 5 13-11 33 1 7 8-14 6z\"/><path fill=\"#769382\" d=\"M25 67l49 2v10l-49-3zm51 3 40 4v8l-40-3z\"/><path fill=\"#648374\" d=\"M13 78V58q0-7 8-7h5l8 6v28l-14-1q-7 0-7-6zm98 12V64q0-6 6-8l14-4q11-1 11 7v19l-19 13z\"/><path fill=\"#91aa9a\" d=\"M13 77V58q0-5 6-5l7 1q5 1 5 6v25l-11-1q-7 0-7-7zm98 11V64q0-6 7-6l7 1v30q-4 5-14 2z\"/><path fill=\"#ab7444\" d=\"m35 45 22-5 7 20-19 7z\"/><path fill=\"#e3ab68\" d=\"m33 43 22-4 6 20-20 6z\"/><path fill=\"#e5dcc4\" d=\"m93 43 19 4-3 19-19-3z\"/></g></svg></div><div class=\"plant\"><svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 90 117\"><path d=\"M44 96 20 42m26 55 9-77M41 94 39 34m5 60 28-40\" stroke=\"#38734a\" fill=\"none\" stroke-width=\"1.8\"/><path fill=\"#48745a\" d=\"M49 53Q39 12 63 6q4 20-14 47ZM30 66Q9 60 9 32q16 2 21 34Z\"/><path fill=\"#77a17c\" d=\"M43 60Q22 23 35 21q17 12 8 39Zm8 23q7-42 24-42-4 29-24 42Z\"/><path fill=\"#cc946a\" d=\"M30 79h31l-5 27H36z\"/><path fill=\"#e6af81\" d=\"M30 79h23l-5 27H36z\"/></svg></div></div>";
