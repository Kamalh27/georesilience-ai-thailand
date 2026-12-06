-- Thai names for districts inside the default AOIs (geoBoundaries only ships romanised names).
-- "Bang Sai" is deliberately omitted: Ayutthaya has two districts with that romanisation
-- (บางไทร and บางซ้าย), so it falls back to the English name.
ALTER TABLE admin_units ADD COLUMN IF NOT EXISTS name_th text;
ALTER TABLE admin_units ADD COLUMN IF NOT EXISTS unit_prefix_th text;  -- อำเภอ | เขต (Bangkok)

UPDATE admin_units u SET name_th = m.th, unit_prefix_th = m.prefix
FROM (VALUES
    ('Bang Ban', 'บางบาล', 'อำเภอ'), ('Bang Bua Thong', 'บางบัวทอง', 'อำเภอ'),
    ('Bang Pa-In', 'บางปะอิน', 'อำเภอ'), ('Bang Pahan', 'บางปะหัน', 'อำเภอ'),
    ('Don Mueang', 'ดอนเมือง', 'เขต'), ('Khlong Luang', 'คลองหลวง', 'อำเภอ'),
    ('Lam Luk Ka', 'ลำลูกกา', 'อำเภอ'), ('Lat Bua Luang', 'ลาดบัวหลวง', 'อำเภอ'),
    ('Lat Lum Kaeo', 'ลาดหลุมแก้ว', 'อำเภอ'), ('Mueang Pathum Thani', 'เมืองปทุมธานี', 'อำเภอ'),
    ('Nakhon Luang', 'นครหลวง', 'อำเภอ'), ('Pa Mok', 'ป่าโมก', 'อำเภอ'),
    ('Pak Kret', 'ปากเกร็ด', 'อำเภอ'), ('Phachi', 'ภาชี', 'อำเภอ'), ('Phak Hai', 'ผักไห่', 'อำเภอ'),
    ('Phra Nakhon Si Ayutthaya', 'พระนครศรีอยุธยา', 'อำเภอ'), ('Sai Mai', 'สายไหม', 'เขต'),
    ('Sam Khok', 'สามโคก', 'อำเภอ'), ('Sena', 'เสนา', 'อำเภอ'), ('Thanyaburi', 'ธัญบุรี', 'อำเภอ'),
    ('Uthai', 'อุทัย', 'อำเภอ'), ('Wang Noi', 'วังน้อย', 'อำเภอ'),
    ('Bang Klam', 'บางกล่ำ', 'อำเภอ'), ('Chana', 'จะนะ', 'อำเภอ'), ('Hat Yai', 'หาดใหญ่', 'อำเภอ'),
    ('Khlong Hoi Khong', 'คลองหอยโข่ง', 'อำเภอ'), ('Khuan Niang', 'ควนเนียง', 'อำเภอ'),
    ('Mueang Songkhla', 'เมืองสงขลา', 'อำเภอ'), ('Na Mom', 'นาหม่อม', 'อำเภอ'),
    ('Rattaphum', 'รัตภูมิ', 'อำเภอ'), ('Singhanakhon', 'สิงหนคร', 'อำเภอ'),
    ('Chiang Saen', 'เชียงแสน', 'อำเภอ'), ('Mae Chan', 'แม่จัน', 'อำเภอ'),
    ('Mae Fa Luang', 'แม่ฟ้าหลวง', 'อำเภอ'), ('Mae Sai', 'แม่สาย', 'อำเภอ')
) AS m(en, th, prefix)
WHERE u.level = 2 AND u.name = m.en;
