-- 智慧停车管理系统 数据库初始化（MySQL 8.0）
CREATE DATABASE IF NOT EXISTS parking
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_general_ci;

-- 如不希望使用 root，可创建独立账号：
-- CREATE USER 'parking'@'localhost' IDENTIFIED BY 'Parking@123456';
-- GRANT ALL PRIVILEGES ON parking.* TO 'parking'@'localhost';
-- FLUSH PRIVILEGES;
