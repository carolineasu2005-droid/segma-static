# statistical_templates.py

def get_process_template(mechanism, mod_pos, x, y, m, w, covars, m1="M1", m2="M2"):
    # 处理协变量字符串
    cov_str = f" + {' + '.join(covars)}" if covars else ""
    
    templates = {
        "base": f"model = smf.ols('{y} ~ {x}{cov_str}', data=df).fit()\nprint(model.summary())",
        
        "mediation": f"""
# Process Model 4 (中介效应)
print('=== a路径 (IV -> M) ===')
model_m = smf.ols('{m} ~ {x}{cov_str}', data=df).fit()
print(model_m.summary())

print('\\n=== b & c\\'路径 (IV + M -> DV) ===')
model_y = smf.ols('{y} ~ {x} + {m}{cov_str}', data=df).fit()
print(model_y.summary())
""",
        
        "moderation": f"""
# Process Model 1 (调节效应)
print('=== 调节效应模型 ===')
model_y = smf.ols('{y} ~ {x} + {w} + {x}:{w}{cov_str}', data=df).fit()
print(model_y.summary())
""",

        "moderated_mediation_a": f"""
# Process Model 7 (前半段有调节的中介)
print('=== 调节前半段 (a路径: X*W) ===')
model_m = smf.ols('{m} ~ {x} + {w} + {x}:{w}{cov_str}', data=df).fit()
print(model_m.summary())

print('\\n=== b & c\\'路径 (IV + M -> DV) ===')
model_y = smf.ols('{y} ~ {x} + {m}{cov_str}', data=df).fit()
print(model_y.summary())
""",
        
        "moderated_mediation_b": f"""
# Process Model 14 (后半段有调节的中介)
print('=== a路径 (IV -> M) ===')
model_m = smf.ols('{m} ~ {x}{cov_str}', data=df).fit()
print(model_m.summary())

print('\\n=== 调节后半段 (b路径: M*W) ===')
# 绝对红线：交互项必须是 M:W，绝不是 X:W！
model_y = smf.ols('{y} ~ {x} + {m} + {w} + {m}:{w}{cov_str}', data=df).fit()
print(model_y.summary())
""",

        "moderated_mediation_c": f"""
# Process Model 5 (直接路径有调节的中介)
print('=== a路径 (IV -> M) ===')
model_m = smf.ols('{m} ~ {x}{cov_str}', data=df).fit()
print(model_m.summary())

print('\\n=== 调节直接路径 (c\\'路径: X*W) ===')
model_y = smf.ols('{y} ~ {x} + {w} + {x}:{w} + {m}{cov_str}', data=df).fit()
print(model_y.summary())
""",

        "moderated_mediation_default": f"""
# Process Model 8 (前后半段均有调节的中介)
print('=== 调节前半段 (a路径: X*W) ===')
model_m = smf.ols('{m} ~ {x} + {w} + {x}:{w}{cov_str}', data=df).fit()
print(model_m.summary())

print('\\n=== 调节直接路径 (c\\'路径: X*W) ===')
model_y = smf.ols('{y} ~ {x} + {w} + {x}:{w} + {m}{cov_str}', data=df).fit()
print(model_y.summary())
""",

        "serial_mediation": f"""
# Process Model 6 (链式多重中介)
print('=== 中介模型1 (IV -> M1) ===')
model_m1 = smf.ols('{m1} ~ {x}{cov_str}', data=df).fit()
print(model_m1.summary())

print('\\n=== 中介模型2 (IV + M1 -> M2) ===')
model_m2 = smf.ols('{m2} ~ {x} + {m1}{cov_str}', data=df).fit()
print(model_m2.summary())

print('\\n=== 结果模型 (IV + M1 + M2 -> DV) ===')
model_y = smf.ols('{y} ~ {x} + {m1} + {m2}{cov_str}', data=df).fit()
print(model_y.summary())
"""
    }
    
    # 路由分发
    if mechanism == "moderated_mediation":
        if mod_pos:
            if "前半段" in mod_pos or mod_pos == "a":
                return templates["moderated_mediation_a"]
            elif "后半段" in mod_pos or mod_pos == "b":
                return templates["moderated_mediation_b"]
            elif "直接路径" in mod_pos or mod_pos == "c_prime":
                return templates["moderated_mediation_c"]
        return templates["moderated_mediation_default"]
    elif mechanism in templates:
        return templates[mechanism]
    else:
        return templates["base"]
