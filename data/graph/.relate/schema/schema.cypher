CREATE CONSTRAINT `call_key` FOR (n:`ToolCall`) REQUIRE (n.`session`, n.`seq`) IS KEY;
CREATE CONSTRAINT `cert_no` FOR (n:`Certificate`) REQUIRE (n.`no`) IS UNIQUE;
CREATE CONSTRAINT `facility_name` FOR (n:`Facility`) REQUIRE (n.`name`) IS UNIQUE;
CREATE CONSTRAINT `ingredient_key` FOR (n:`Ingredient`) REQUIRE (n.`key`) IS UNIQUE;
CREATE CONSTRAINT `origin_name` FOR (n:`Origin`) REQUIRE (n.`name`) IS UNIQUE;
CREATE CONSTRAINT `product_name` FOR (n:`Product`) REQUIRE (n.`name`) IS UNIQUE;
CREATE CONSTRAINT `session_id` FOR (n:`Session`) REQUIRE (n.`id`) IS UNIQUE;
CREATE CONSTRAINT `supplier_name` FOR (n:`Supplier`) REQUIRE (n.`name`) IS UNIQUE;
