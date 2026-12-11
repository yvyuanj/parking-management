"""用 PyMySQL 顶替 MySQLdb，免去本地编译 mysqlclient。"""
try:
    import pymysql

    pymysql.install_as_MySQLdb()
except ImportError:  # 未安装 PyMySQL 时交给 Django 自行报错
    pass
