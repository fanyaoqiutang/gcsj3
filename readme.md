安装依赖
    pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
重写依赖
    pip freeze > requirements.txt


# 数据说明

本目录数据不入 git，通过分享文件获取。

## 文件清单

data/
├─ chengdu_walk_road.{shp, shx, dbf, prj}
├─ chengdu_subway_station.{shp, shx, dbf, prj}
├─ chengdu_subway_line.{shp, shx, dbf, prj}
└─ chengdu_scenic_points.{shp, shx, dbf, prj}

## 坐标系约定

全部为 EPSG:4326 (WGS84)。
